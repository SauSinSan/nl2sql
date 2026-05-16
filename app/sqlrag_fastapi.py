import logging
import re
from typing import List, Dict, Any, Optional
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from sqlalchemy import create_engine, inspect, text, MetaData
from sqlalchemy.engine.base import Engine
from langchain.embeddings import SentenceTransformerEmbeddings
from langchain.vectorstores import FAISS
from langchain.prompts import PromptTemplate
from langchain.llms import Ollama
from langchain.chains import LLMChain

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(
    title="SQL RAG Agent API",
    description="API for generating and executing SQL queries from natural language",
    version="1.0.0"
)

class SQLRAGAgent:
    def __init__(self):
        self.engine = self._connect_db()
        
        self.embeddings = SentenceTransformerEmbeddings(model_name="all-MiniLM-L6-v2")
        
        self.schema_info = self._extract_schema_info()
        
        self.column_to_table_map = self._create_column_table_map()
        
        self.similar_columns = self._identify_similar_columns()
        
        self.schema_chunks = self._create_schema_chunks()
        
        self.vector_store = FAISS.from_texts(self.schema_chunks, self.embeddings)
        
        self.llm = Ollama(model="sqlcoder", base_url="http://localhost:11434", temperature=0)
        
        self.prompt = PromptTemplate(
            input_variables=["context", "question"],
            template="""
You are an expert SQL developer specializing in Microsoft SQL Server. Convert the following natural language question into a valid, efficient SQL Server query.

DATABASE SCHEMA:
{context}

RULES FOR QUERY GENERATION:
1. Only use tables and columns that exist in the schema provided above.
2. Enclose string values in single quotes ('like this').
3. For case-insensitive string comparisons, use: 
   WHERE column_name LIKE '%value%' COLLATE SQL_Latin1_General_CP1_CI_AS
4. Join tables when necessary using proper JOIN syntax with appropriate ON conditions.
5. Use aliases for table names to make the query more readable.
6. When filtering by dates, use CONVERT or CAST functions if needed.
7. Include proper WHERE clauses to filter results as specified in the question.
8. Use appropriate aggregate functions (SUM, COUNT, AVG, etc.) when needed.
9. For pagination, use ORDER BY with OFFSET-FETCH syntax.
10. Use appropriate indexes when available to optimize performance.
11. Keep queries simple and efficient - avoid unnecessary subqueries.
12. IMPORTANT: Be careful with column names that might be similar across tables. For example:
    - Students table has an "id" column (NOT "did")
    - Departments table has a "did" column (NOT "id")
    Always verify that you're using the correct column for each table.

USER QUESTION:
{question}

SQL QUERY:
"""
        )
        self.chain = LLMChain(llm=self.llm, prompt=self.prompt)

    def _connect_db(self) -> Engine:
        """Connect to SQL Server database."""
        connection_string = (
            "mssql+pyodbc://LAPTOP-DM1L6NGK\\SQLEXPRESS/ppt?"
            "trusted_connection=yes&"
            "driver=ODBC+Driver+17+for+SQL+Server"
        )
        try:
            engine = create_engine(connection_string)
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            logger.info("✅ Connected to SQL database.")
            return engine
        except Exception as e:
            logger.error(f"❌ DB connection failed: {str(e)}")
            raise

    def _extract_schema_info(self) -> dict:
        """
        Extract comprehensive schema information from the database, including:
        - Tables and their columns with data types
        - Primary keys
        - Foreign keys and relationships
        - Indexes
        """
        inspector = inspect(self.engine)
        schema_info = {}
        
        tables = inspector.get_table_names()
        
        for table in tables:
            table_info = {
                "columns": {},
                "primary_key": inspector.get_pk_constraint(table).get('constrained_columns', []),
                "foreign_keys": [],
                "indexes": []
            }
            
            columns = inspector.get_columns(table)
            for col in columns:
                table_info["columns"][col['name']] = {
                    "type": str(col['type']),
                    "nullable": col.get('nullable', True)
                }
            
            fks = inspector.get_foreign_keys(table)
            for fk in fks:
                table_info["foreign_keys"].append({
                    "referred_table": fk['referred_table'],
                    "referred_columns": fk['referred_columns'],
                    "constrained_columns": fk['constrained_columns']
                })
            
            indexes = inspector.get_indexes(table)
            for idx in indexes:
                table_info["indexes"].append({
                    "name": idx['name'],
                    "columns": idx['column_names'],
                    "unique": idx['unique']
                })
            
            schema_info[table] = table_info
        
        logger.info(f"✅ Extracted schema for {len(tables)} tables")
        return schema_info
    
    def _create_column_table_map(self) -> dict:
        """
        Create a mapping of column names to their tables.
        This helps identify which columns belong to which tables, particularly useful
        for identifying columns with similar names across different tables.
        """
        column_to_table = {}
        for table_name, table_info in self.schema_info.items():
            for col_name in table_info["columns"].keys():
                if col_name not in column_to_table:
                    column_to_table[col_name] = []
                column_to_table[col_name].append(table_name)
        
        for col_name, tables in column_to_table.items():
            if len(tables) > 1:
                logger.info(f"⚠️ Column '{col_name}' appears in multiple tables: {', '.join(tables)}")
        
        return column_to_table
    
    def _identify_similar_columns(self) -> list:
        """
        Identify columns with similar names across different tables.
        These are potential sources of confusion for the LLM.
        """
        similar_columns = []
        all_columns = list(self.column_to_table_map.keys())
        
        for i, col1 in enumerate(all_columns):
            for col2 in all_columns[i+1:]:
                similarity = self._string_similarity(col1.lower(), col2.lower())
                if similarity > 0.5:  
                    tables1 = self.column_to_table_map[col1]
                    tables2 = self.column_to_table_map[col2]
                    
                    if not set(tables1).issubset(set(tables2)) and not set(tables2).issubset(set(tables1)):
                        similar_columns.append((col1, col2, tables1, tables2))
                        logger.info(f"⚠️ Similar columns identified: '{col1}' in {tables1} and '{col2}' in {tables2}")
        
        return similar_columns

    def _create_schema_chunks(self) -> list:
        """
        Create formatted text chunks from schema information for vector embedding.
        Each chunk represents a meaningful unit of schema information.
        """
        chunks = []
        
        tables_overview = "Database tables: " + ", ".join(self.schema_info.keys())
        chunks.append(tables_overview)
        
        for table_name, table_info in self.schema_info.items():
            columns_text = []
            for col_name, col_info in table_info["columns"].items():
                nullable_str = "NULL" if col_info["nullable"] else "NOT NULL"
                columns_text.append(f"- {col_name} ({col_info['type']}, {nullable_str}) - belongs to {table_name} table")
            
            table_chunk = f"TABLE: {table_name}\nCOLUMNS (exclusive to {table_name}):\n" + "\n".join(columns_text)
            if table_info["primary_key"]:
                table_chunk += f"\nPRIMARY KEY: {', '.join(table_info['primary_key'])}"
            chunks.append(table_chunk)
            
            if table_info["foreign_keys"]:
                relations = []
                for fk in table_info["foreign_keys"]:
                    relations.append(
                        f"- {table_name}.{', '.join(fk['constrained_columns'])} → "
                        f"{fk['referred_table']}.{', '.join(fk['referred_columns'])}"
                    )
                relations_chunk = f"RELATIONSHIPS for {table_name}:\n" + "\n".join(relations)
                chunks.append(relations_chunk)
            
            if table_info["indexes"]:
                indexes = []
                for idx in table_info["indexes"]:
                    unique_str = "UNIQUE" if idx["unique"] else "NON-UNIQUE"
                    indexes.append(f"- {idx['name']}: {unique_str} on ({', '.join(idx['columns'])})")
                indexes_chunk = f"INDEXES for {table_name}:\n" + "\n".join(indexes)
                chunks.append(indexes_chunk)
        
        if self.similar_columns:
            confusion_warnings = ["IMPORTANT COLUMN DISTINCTIONS TO AVOID CONFUSION:"]
            for col1, col2, tables1, tables2 in self.similar_columns:
                confusion_warnings.append(
                    f"- '{col1}' is in {', '.join(tables1)} table(s) (NOT in {', '.join(tables2)})"
                )
                confusion_warnings.append(
                    f"- '{col2}' is in {', '.join(tables2)} table(s) (NOT in {', '.join(tables1)})"
                )
            chunks.append("\n".join(confusion_warnings))
        
        sample_queries = [
            f"-- Query to select all records from {next(iter(self.schema_info.keys()))}",
            f"SELECT * FROM {next(iter(self.schema_info.keys()))}",
        ]
        chunks.append("SAMPLE QUERIES:\n" + "\n\n".join(sample_queries))
        
        logger.info(f"✅ Created {len(chunks)} schema chunks for embedding")
        return chunks

    def _retrieve_schema_context(self, question: str, k: int = 5) -> str:
        """
        Retrieve relevant schema context for the given question from the vector store.
        Includes more chunks for better context and formats them for readability.
        """
        docs = self.vector_store.similarity_search(question, k=k)
        context_parts = [doc.page_content for doc in docs]
        
        if not any("Database tables:" in part for part in context_parts):
            tables_overview = "Database tables: " + ", ".join(self.schema_info.keys())
            context_parts.insert(0, tables_overview)
        
        has_column_warnings = any("IMPORTANT COLUMN DISTINCTIONS" in part for part in context_parts)
        if not has_column_warnings and self.similar_columns:
            confusion_warnings = ["IMPORTANT COLUMN DISTINCTIONS TO AVOID CONFUSION:"]
            for col1, col2, tables1, tables2 in self.similar_columns:
                confusion_warnings.append(
                    f"- '{col1}' is in {', '.join(tables1)} table(s) (NOT in {', '.join(tables2)})"
                )
                confusion_warnings.append(
                    f"- '{col2}' is in {', '.join(tables2)} table(s) (NOT in {', '.join(tables1)})"
                )
            context_parts.append("\n".join(confusion_warnings))
        
        formatted_context = "\n\n".join(context_parts)
        logger.debug(f"Retrieved context:\n{formatted_context}")
        return formatted_context

    def generate_sql(self, question: str) -> str:
        """Generate SQL from natural language question with improved context."""
        logger.info(f"🧠 Generating SQL for: {question}")
        
        context = self._retrieve_schema_context(question)
        
        response = self.chain.run(context=context, question=question)
        logger.debug(f"Raw SQL generated: {response}")
        
        cleaned_sql = self._clean_sql(response)
        
        cleaned_sql = self._check_column_confusion(cleaned_sql)
        
        validated_sql = self._validate_sql_against_schema(cleaned_sql)
        
        logger.info(f"✅ Final SQL: {validated_sql}")
        return validated_sql

    def _clean_sql(self, sql: str) -> str:
        """Clean up the SQL output from the LLM."""
        sql = sql.strip().replace("<s>", "").replace("</s>", "").replace("#", "")
        
        sql = re.sub(r"[`\"]([^`\"]+)[`\"]", r"[\1]", sql)
        
        sql = re.sub(r"\bILIKE\b", "LIKE", sql, flags=re.IGNORECASE)
        
        sql = re.sub(r"\bIKE\b", "LIKE", sql, flags=re.IGNORECASE)
        
        sql = sql.strip(" ;")
        match = re.search(r"(SELECT|INSERT|UPDATE|DELETE)\s.+", sql, re.IGNORECASE | re.DOTALL)
        if match:
            return match.group(0).strip()
        
        logger.error(f"❌ Invalid SQL generated: {sql}")
        raise ValueError("❌ Invalid SQL generated: must start with SELECT, INSERT, UPDATE, or DELETE.")

    def _check_column_confusion(self, sql: str) -> str:
        """
        Check for commonly confused columns between tables and fix them.
        This specifically addresses cases like using 'did' in Students table and 'id' in Departments table.
        """
        original_sql = sql
        
        for col1, col2, tables1, tables2 in self.similar_columns:
            for table in tables2:
                pattern = rf'\b{re.escape(table)}\.{re.escape(col1)}\b'
                if re.search(pattern, sql, re.IGNORECASE):
                    correct_col = None
                    for possible_col, possible_tables in self.column_to_table_map.items():
                        if table in possible_tables and self._string_similarity(possible_col, col1) > 0.5:
                            correct_col = possible_col
                            break
                    
                    if correct_col:
                        logger.info(f"Fixing column confusion: {table}.{col1} → {table}.{correct_col}")
                        sql = re.sub(pattern, f"{table}.{correct_col}", sql, flags=re.IGNORECASE)
            
            for table in tables1:
                pattern = rf'\b{re.escape(table)}\.{re.escape(col2)}\b'
                if re.search(pattern, sql, re.IGNORECASE):
                    correct_col = None
                    for possible_col, possible_tables in self.column_to_table_map.items():
                        if table in possible_tables and self._string_similarity(possible_col, col2) > 0.5:
                            correct_col = possible_col
                            break
                    
                    if correct_col:
                        logger.info(f"Fixing column confusion: {table}.{col2} → {table}.{correct_col}")
                        sql = re.sub(pattern, f"{table}.{correct_col}", sql, flags=re.IGNORECASE)
        
        if "Students" in self.schema_info and "id" in self.schema_info["Students"]["columns"]:
            sql = re.sub(r'\bStudents\.did\b', 'Students.id', sql, flags=re.IGNORECASE)
        
        if "Departments" in self.schema_info and "did" in self.schema_info["Departments"]["columns"]:
            sql = re.sub(r'\bDepartments\.id\b', 'Departments.did', sql, flags=re.IGNORECASE)
        
        if sql != original_sql:
            logger.info("✅ Fixed column confusion in SQL")
        
        return sql

    def _validate_sql_against_schema(self, sql: str) -> str:
        """
        Validate and correct SQL against the known schema.
        Checks table and column names and attempts to fix common issues.
        """
        sql_upper = sql.upper()
        corrected_sql = sql
        alias_pattern = r'(\w+)(?:\s+AS)?\s+(\w+)(?=\s+FROM|\s+JOIN|\s+,|\s+ON|\s+WHERE|\s+GROUP|\s+ORDER|\s+HAVING|\s+LIMIT|\s+$)'
        aliases = {alias.lower(): table.lower() for table, alias in re.findall(alias_pattern, sql, re.IGNORECASE)}
        
        for table_name in self.schema_info.keys():
            table_pattern = r'\b' + re.escape(table_name) + r'\b'
            
            if not re.search(table_pattern, sql, re.IGNORECASE):
                
                for word in re.findall(r'\b\w+\b', sql):
                    if len(word) > 3 and word.lower() not in aliases: 
                        similarity = self._string_similarity(word.lower(), table_name.lower())
                        if similarity > 0.7:  
                            logger.info(f"Replacing potential table misspelling: {word} → {table_name}")
                            corrected_sql = re.sub(r'\b' + re.escape(word) + r'\b', table_name, corrected_sql, flags=re.IGNORECASE)
        
        for table_name, table_info in self.schema_info.items():
            if re.search(r'\b' + re.escape(table_name) + r'\b', corrected_sql, re.IGNORECASE):
                valid_columns = list(table_info["columns"].keys())
                
                column_pattern = r'\b' + re.escape(table_name) + r'\.(\w+)\b'
                for match in re.finditer(column_pattern, corrected_sql, re.IGNORECASE):
                    column_name = match.group(1)
                    if not any(col.lower() == column_name.lower() for col in valid_columns):
                        best_match = None
                        best_score = 0
                        for valid_col in valid_columns:
                            score = self._string_similarity(column_name.lower(), valid_col.lower())
                            if score > 0.6 and score > best_score: 
                                best_match = valid_col
                                best_score = score
                        
                        if best_match:
                            old_ref = f"{match.group(0)}"
                            new_ref = f"{table_name}.{best_match}"
                            logger.info(f"Replacing column reference: {old_ref} → {new_ref}")
                            corrected_sql = corrected_sql.replace(old_ref, new_ref)
        
        return corrected_sql

    def _string_similarity(self, s1: str, s2: str) -> float:
        """
        Calculate string similarity using Levenshtein distance.
        Returns a value between 0 (no similarity) and 1 (identical).
        """
        import Levenshtein
        distance = Levenshtein.distance(s1, s2)
        max_len = max(len(s1), len(s2))
        if max_len == 0:
            return 1.0 
        return 1 - (distance / max_len)

    def execute_sql(self, sql: str) -> list:
        """Execute SQL query and return results as list of dictionaries."""
        logger.info(f"Executing SQL: {sql}")
        
        sql_upper = sql.upper().strip()
        forbidden = ['DROP', 'TRUNCATE', 'ALTER', 'EXEC', 'XP_', ';--']
        if any(cmd in sql_upper for cmd in forbidden):
            raise ValueError("❌ Dangerous SQL detected!")
        
        try:
            with self.engine.connect() as conn:
                result = conn.execute(text(sql))
                return [dict(row._mapping) for row in result]
        except Exception as e:
            logger.error(f"❌ Query failed: {str(e)}")
            raise

    def validate_query_efficiency(self, sql: str) -> dict:
        """
        Analyze query efficiency using SQL Server's execution plan.
        Returns information about the query plan and suggestions for optimization.
        """
        try:
            with self.engine.connect() as conn:
                result = conn.execute(text(f"SET SHOWPLAN_XML ON; {sql}; SET SHOWPLAN_XML OFF;"))
                plan_xml = result.fetchone()[0] if result.rowcount > 0 else None
                
                analysis = {
                    "has_plan": plan_xml is not None,
                    "table_scans": plan_xml.count("Table Scan") if plan_xml else 0,
                    "index_scans": plan_xml.count("Index Scan") if plan_xml else 0, 
                    "index_seeks": plan_xml.count("Index Seek") if plan_xml else 0,
                    "suggestions": []
                }
                
                # Add suggestions based on the plan
                if analysis["table_scans"] > 0:
                    analysis["suggestions"].append("Query contains table scans. Consider adding indexes.")
                
                return analysis
        except Exception as e:
            logger.warning(f"Could not analyze query efficiency: {str(e)}")
            return {"error": str(e)}

    def close(self):
        """Close database connection."""
        self.engine.dispose()
        logger.info("🔌 DB connection closed.")

try:
    import Levenshtein
except ImportError:
    logger.warning("Levenshtein package not found. Installing...")
    import subprocess
    subprocess.check_call(["pip", "install", "python-Levenshtein"])
    import Levenshtein

class QueryRequest(BaseModel):
    question: str

class QueryResponse(BaseModel):
    sql: str
    results: List[Dict[str, Any]]
    execution_time_ms: float

class EfficiencyRequest(BaseModel):
    sql: str

class EfficiencyResponse(BaseModel):
    analysis: Dict[str, Any]

class SchemaResponse(BaseModel):
    tables: Dict[str, Any]

# Initialize the SQLRAGAgent
sql_agent = SQLRAGAgent()

# FastAPI routes
@app.get("/")
async def root():
    return {"message": "SQL RAG Agent API is running"}

@app.get("/schema", response_model=SchemaResponse)
async def get_schema():
    """Get database schema information"""
    return {"tables": sql_agent.schema_info}

@app.post("/generate", response_model=QueryResponse)
async def generate_and_execute(request: QueryRequest):
    """Generate SQL from natural language and execute it"""
    import time
    
    try:
        # Generate SQL
        sql = sql_agent.generate_sql(request.question)
        
        # Execute SQL with timing
        start_time = time.time()
        results = sql_agent.execute_sql(sql)
        execution_time = (time.time() - start_time) * 1000  
        
        return {
            "sql": sql,
            "results": results,
            "execution_time_ms": round(execution_time, 2)
        }
    except Exception as e:
        logger.error(f"Error processing query: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/analyze", response_model=EfficiencyResponse)
async def analyze_query(request: EfficiencyRequest):
    """Analyze query efficiency"""
    try:
        analysis = sql_agent.validate_query_efficiency(request.sql)
        return {"analysis": analysis}
    except Exception as e:
        logger.error(f"Error analyzing query: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/generate-sql")
async def generate_sql_only(request: QueryRequest):
    """Generate SQL from natural language without executing it"""
    try:
        sql = sql_agent.generate_sql(request.question)
        return {"sql": sql}
    except Exception as e:
        logger.error(f"Error generating SQL: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/execute-sql")
async def execute_sql_only(request: EfficiencyRequest):
    """Execute provided SQL query"""
    try:
        results = sql_agent.execute_sql(request.sql)
        return {"results": results}
    except Exception as e:
        logger.error(f"Error executing SQL: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@app.on_event("shutdown")
def shutdown_event():
    sql_agent.close()
    logger.info("Application shutting down, database connection closed.")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)