import logging, re, time
from typing import Any, Dict, List
import pandas as pd
from sqlalchemy import text
from langchain.chains import LLMChain

from .config import settings
from .db import get_engine
from .schema_introspect import extract_schema_info
from .utils.similarity import similarity
from .utils.sql_clean import clean_llm_sql
from .rag.embeddings import get_embeddings
from .rag.prompt import PROMPT
from .rag.vectorstore import build_vectorstore, retrieve_context
from collections import deque

# NOTE: in new LangChain versions:
# from langchain_community.llms import Ollama
from langchain_community.llms import Ollama

log = logging.getLogger(__name__)


class SQLRAGAgent:
    def __init__(self):
        self.engine = get_engine()
        self.embeddings = get_embeddings()
        self.schema_info = extract_schema_info(self.engine)
        self.column_to_table = self._build_col_table_map()
        self.similar_columns = self._find_similar_columns()
        self.schema_graph = self._build_schema_graph()
        self.schema_chunks = self._build_schema_chunks()
        self.vector_store = build_vectorstore(self.schema_chunks, self.embeddings)

        log.info(f"📊 LOADED SCHEMA INFO:\n{self.schema_info}")

        self.llm = Ollama(
            model=settings.ollama_model,
            base_url=settings.ollama_base_url,
            temperature=0,
        )
        self.chain = LLMChain(llm=self.llm, prompt=PROMPT)

    # ---------- schema utilities ----------
    def _build_col_table_map(self) -> Dict[str, List[str]]:
        m: Dict[str, List[str]] = {}
        for t, info in self.schema_info.items():
            for c in info["columns"].keys():
                m.setdefault(c, []).append(t)
        return m

    def _find_similar_columns(self) -> list[tuple[str, str, List[str], List[str]]]:
        cols = list(self.column_to_table.keys())
        sims = []
        for i, c1 in enumerate(cols):
            for c2 in cols[i + 1 :]:
                if similarity(c1, c2) > 0.5:
                    t1, t2 = self.column_to_table[c1], self.column_to_table[c2]
                    if not set(t1).issubset(t2) and not set(t2).issubset(t1):
                        sims.append((c1, c2, t1, t2))
        return sims

    def _build_schema_chunks(self) -> List[str]:
        chunks = []
        chunks.append("Database tables: " + ", ".join(self.schema_info.keys()))
        for t, info in self.schema_info.items():
            cols = []
            for col, meta in info["columns"].items():
                n = "NULL" if meta["nullable"] else "NOT NULL"
                cols.append(f"- {col} ({meta['type']}, {n}) - belongs to {t} table")
            s = f"TABLE: {t}\nCOLUMNS (exclusive to {t}):\n" + "\n".join(cols)
            if info["primary_key"]:
                s += f"\nPRIMARY KEY: {', '.join(info['primary_key'])}"
            chunks.append(s)

            if info["foreign_keys"]:
                relations = []
                for fk in info["foreign_keys"]:
                    relations.append(
                        f"- {t}.{', '.join(fk['constrained_columns'])} → "
                        f"{fk['referred_table']}.{', '.join(fk['referred_columns'])}"
                    )
                chunks.append(f"RELATIONSHIPS for {t}:\n" + "\n".join(relations))

            if info["indexes"]:
                idxs = []
                for idx in info["indexes"]:
                    u = "UNIQUE" if idx["unique"] else "NON-UNIQUE"
                    idxs.append(
                        f"- {idx['name']}: {u} on ({', '.join(idx['columns'])})"
                    )
                chunks.append(f"INDEXES for {t}:\n" + "\n".join(idxs))

        if self.similar_columns:
            warn = ["IMPORTANT COLUMN DISTINCTIONS TO AVOID CONFUSION:"]
            for c1, c2, t1, t2 in self.similar_columns:
                warn.append(f"- '{c1}' is in {', '.join(t1)} (NOT in {', '.join(t2)})")
                warn.append(f"- '{c2}' is in {', '.join(t2)} (NOT in {', '.join(t1)})")
            chunks.append("\n".join(warn))
        return chunks

    # ---------- generation ----------
    def _retrieve_context(self, question: str) -> str:
        addl = []
        if self.similar_columns:
            addl.append(
                "IMPORTANT COLUMN DISTINCTIONS TO AVOID CONFUSION: see schema chunks."
            )
        return retrieve_context(
            self.vector_store, question, addl_parts=addl, k=settings.faiss_top_k
        )

    def generate_sql(self, question: str) -> str:
        ctx = self._retrieve_context(question)

        attempts = []
        max_attempts = 3

        prev_sql = None
        prev_error = None

        log.info(f"📥 Question: {question}")

        for attempt in range(max_attempts):
            log.info(f"🔁 Attempt {attempt + 1}/{max_attempts}")

            try:
                # =======================
                # STEP 0: CONTEXT CHECK (FIXED)
                # =======================

                keyword_match = self._keyword_schema_match(question)
                vector_match = self._is_in_schema_context(question)

                log.info(f"🔑 Keyword match: {keyword_match}")
                log.info(f"📊 Vector match: {vector_match}")

                # ✅ Allow if ANY signal is positive
                if not (keyword_match or vector_match):
                    log.warning("🚫 Out of schema context")
                    raise ValueError("OUT_OF_CONTEXT")
                
                # =======================
                # STEP 1: GENERATE SQL
                # =======================
                if attempt == 0:
                    log.info("⚙️ Generating initial SQL...")
                    result = self.chain.invoke({
                        "context": ctx,
                        "question": question
                    })
                else:
                    log.warning(f"⚠️ Retry due to error: {prev_error}")

                    # ---- Extract invalid columns ----
                    invalid_columns = []
                    if prev_error:
                        matches = re.findall(r"Invalid columns: ([\w,\s]+)", prev_error)
                        if matches:
                            invalid_columns = [c.strip() for c in matches[0].split(",")]

                    log.info(f"🔍 Invalid columns detected: {invalid_columns}")

                    # ---- Column suggestions ----
                    column_suggestions = self._get_similar_columns(invalid_columns)
                    log.info(f"🧠 Column suggestions: {column_suggestions}")

                    # ---- Final attempt fallback ----
                    if attempt == max_attempts - 1:
                        log.warning("⚠️ Final attempt → forcing simple SQL")

                        retry_prompt = f"""
                        USER QUESTION:
                        {question}

                        Generate a SIMPLE SQL query.

                        RULES:
                        - Use only ONE table
                        - NO JOIN
                        - NO WHERE unless required
                        - Use SELECT * if unsure

                        Return ONLY SQL.
                        """
                    else:
                        retry_prompt = self._build_retry_prompt(
                            question, prev_sql, prev_error, attempt, column_suggestions
                        )

                    result = self.chain.invoke({
                        "context": ctx,
                        "question": retry_prompt
                    })

                raw = result["text"] if isinstance(result, dict) else str(result)
                log.info(f"🧾 Raw SQL:\n{raw}")

                # =======================
                # STEP 2: CLEAN SQL
                # =======================
                sql = clean_llm_sql(raw)
                log.info(f"🧹 Cleaned SQL:\n{sql}")

                # =======================
                # STEP 3: STRUCTURAL FIXES
                # =======================
                sql = self._fix_column_confusion(sql)

                # 🔥 Schema validation (tables + columns)
                sql = self._validate_against_schema(sql)

                # 🔥 Join correction (ONLY if needed)
                sql = self._fix_joins_using_graph(sql)

                # 🔥 Join validation (FK-based)
                sql = self._validate_joins(sql)

                # =======================
                # STEP 4: SEMANTIC CHECK
                # =======================
                if not self._semantic_check(question, sql):
                    raise ValueError("Semantic validation failed")

                # =======================
                # STEP 5: EXECUTION CHECK
                # =======================
                log.info("🛢 Executing SQL...")
                try:
                    _ = self.execute_sql(sql)
                    log.info("✅ Execution successful!")
                    return sql  # ✅ FINAL SUCCESS

                except Exception as exec_err:
                    prev_sql = sql
                    prev_error = str(exec_err)

                    log.error(f"❌ Execution failed: {prev_error}")
                    attempts.append((sql, prev_error, attempt))

            except Exception as e:
                prev_error = str(e)

                # 🚫 STOP RETRY LOOP IMMEDIATELY
                if prev_error == "OUT_OF_CONTEXT":
                    log.warning("🚫 Breaking retry loop: Out of context")
                    raise ValueError("OUT_OF_CONTEXT")

                prev_sql = raw if 'raw' in locals() else None

                log.error(f"🔥 Generation failed: {prev_error}")
                attempts.append((prev_sql, prev_error, attempt))

        # =======================
        # FINAL FALLBACK
        # =======================
        log.warning("⚠️ All retries failed. Selecting best attempt...")
        best_sql = self._select_best_sql(attempts)

        log.warning(f"🏁 Final fallback SQL:\n{best_sql}")
        return best_sql

    def _fix_column_confusion(self, sql: str) -> str:
        original = sql
        for col1, col2, tables1, tables2 in self.similar_columns:
            for t in tables2:
                pat = rf"\b{t}\.{col1}\b"
                if re.search(pat, sql, re.IGNORECASE):
                    # replace with best matching valid column in table t
                    valid_cols = list(self.schema_info[t]["columns"].keys())
                    best = max(valid_cols, key=lambda vc: similarity(vc, col1), default=None)
                    if best and similarity(best, col1) > 0.5:
                        sql = re.sub(pat, f"{t}.{best}", sql, flags=re.IGNORECASE)
            for t in tables1:
                pat = rf"\b{t}\.{col2}\b"
                if re.search(pat, sql, re.IGNORECASE):
                    valid_cols = list(self.schema_info[t]["columns"].keys())
                    best = max(valid_cols, key=lambda vc: similarity(vc, col2), default=None)
                    if best and similarity(best, col2) > 0.5:
                        sql = re.sub(pat, f"{t}.{best}", sql, flags=re.IGNORECASE)

        # specific safeguard from your original code
        if "Students" in self.schema_info and "id" in self.schema_info["Students"]["columns"]:
            sql = re.sub(r"\bStudents\.did\b", "Students.id", sql, flags=re.IGNORECASE)
        if "Departments" in self.schema_info and "did" in self.schema_info["Departments"]["columns"]:
            sql = re.sub(r"\bDepartments\.id\b', 'Departments.did", sql, flags=re.IGNORECASE)

        return sql if sql != original else sql

    def _validate_against_schema(self, sql: str) -> str:
        corrected = sql

        # -----------------------
        # STEP 1: Extract aliases
        # -----------------------
        alias_map = {}

        matches = re.findall(
            r"(FROM|JOIN)\s+(\w+)(?:\s+AS)?\s+(\w+)",
            corrected,
            re.IGNORECASE
        )

        for _, table, alias in matches:
            alias_map[alias] = table.lower()

        # handle direct table usage
        for table in self.schema_info.keys():
            if re.search(r"\b" + re.escape(table) + r"\b", corrected, re.IGNORECASE):
                alias_map[table] = table

        # -----------------------
        # STEP 2: Validate columns
        # -----------------------
        for match in re.finditer(r"(\w+)\.(\w+)", corrected):
            alias, col = match.groups()

            table = alias_map.get(alias)
            if not table:
                continue

            table = table.lower()
            col_l = col.lower()

            valid_cols = list(self.schema_info[table]["columns"].keys())

            if col_l not in valid_cols:
                best = max(valid_cols, key=lambda vc: similarity(vc, col_l), default=None)

                if best and similarity(best, col_l) > 0.7:
                    log.warning(f"🔧 Fixing column: {alias}.{col} → {alias}.{best}")
                    corrected = corrected.replace(f"{alias}.{col}", f"{alias}.{best}")
                else:
                    # 🔥 REMOVE invalid column completely
                    log.warning(f"❌ Removing invalid column '{alias}.{col}'")
                    corrected = re.sub(rf"{alias}\.{col}\s*,?", "", corrected)

        return corrected

    # ---------- execution / analysis ----------
    def execute_sql(self, sql: str) -> List[Dict[str, Any]]:
        bad = ["DROP", "TRUNCATE", "ALTER", "EXEC", "XP_", ";--"]
        up = sql.upper()

        if any(b in up for b in bad):
            raise ValueError("Dangerous SQL detected.")

        try:
            with self.engine.connect() as conn:
                res = conn.execute(text(sql))
                return [dict(row._mapping) for row in res]

        except Exception as e:
            # 🔥 Clean error message
            msg = str(e)
            #msg = msg.split("]")[-1]  # remove driver noise
            matches = re.findall(r"Invalid column name '([^']+)'", msg)
            if matches:
                msg = "Invalid columns: " + ", ".join(matches)
            
            # detect invalid table
            table_matches = re.findall(r"Invalid object name '([^']+)'", msg)
            if table_matches:
                msg += f" | Invalid tables: {', '.join(table_matches)}"
            
            raise ValueError(f"SQL Execution Error: {msg}")

    def efficiency(self, sql: str) -> Dict[str, Any]:
        # SQL Server SHOWPLAN may require permissions; keep simple fallback
        try:
            with self.engine.connect() as conn:
                result = conn.execute(
                    text(f"SET SHOWPLAN_XML ON; {sql}; SET SHOWPLAN_XML OFF;")
                )
                plan_xml = (
                    result.fetchone()[0]
                    if result.rowcount and result.returns_rows
                    else None
                )
                return {
                    "has_plan": plan_xml is not None,
                    "table_scans": plan_xml.count("Table Scan") if plan_xml else 0,
                    "index_scans": plan_xml.count("Index Scan") if plan_xml else 0,
                    "index_seeks": plan_xml.count("Index Seek") if plan_xml else 0,
                    "suggestions": (
                        ["Add indexes to avoid table scans"]
                        if plan_xml and "Table Scan" in plan_xml
                        else []
                    ),
                }
        except Exception as e:
            return {"error": str(e)}
    
    def _build_retry_prompt(self, question, bad_sql, error, attempt, column_suggestions=None):
        schema_summary = "\n".join([
            f"{t}: {', '.join(info['columns'].keys())}"
            for t, info in self.schema_info.items()
        ])

        # -----------------------
        # Table suggestions
        # -----------------------
        tables = list(self.schema_info.keys())
        suggestions = []

        if bad_sql:
            words = re.findall(r"\b\w+\b", bad_sql)
            for word in words:
                for t in tables:
                    if similarity(word.lower(), t.lower()) > 0.6:
                        suggestions.append(t)

        table_suggestion_text = ", ".join(set(suggestions)) if suggestions else "None"

        # -----------------------
        # Column suggestions
        # -----------------------
        column_hint_text = ""
        if column_suggestions:
            for bad_col, matches in column_suggestions.items():
                if matches:
                    column_hint_text += f"\n- {bad_col} → {', '.join(matches)}"

        return f"""
            The previous SQL query FAILED and must be FIXED.

            USER QUESTION:
            {question}

            PREVIOUS SQL:
            {bad_sql}

            ERROR:
            {error}

            DATABASE SCHEMA:
            {schema_summary}

            TABLE SUGGESTIONS:
            {table_suggestion_text}

            COLUMN HINTS:
            {column_hint_text if column_hint_text else "None"}

            CRITICAL RULES:
            - Use ONLY tables from schema
            - Replace invalid tables using suggestions
            - Replace invalid columns using hints
            - NEVER reuse invalid column names
            - DO NOT invent new columns

            SIMPLIFICATION RULES (VERY IMPORTANT):
            - If query is simple → use ONLY ONE table
            - DO NOT use JOIN unless absolutely required
            - DO NOT add WHERE conditions unless asked
            - If unsure → use SELECT * FROM correct table

            Return ONLY SQL.

            Attempt {attempt + 1}
            """
    
    def _select_best_sql(self, attempts):
        def score(item):
            sql, error, attempt = item

            if sql is None:
                return 100

            error = error.lower()

            if "invalid object name" in error:
                return 10
            if "syntax" in error:
                return 20
            if "column" in error:
                return 15

            return 50

        best = min(attempts, key=score)

        return best[0] if best[0] else "SELECT 1"

    def _get_similar_columns(self, invalid_columns, table=None):
        """
        Table-aware column suggestions
        """
        suggestions = {}

        if table and table in self.schema_info:
            valid_cols = list(self.schema_info[table]["columns"].keys())
        else:
            # fallback: all columns
            valid_cols = []
            for t in self.schema_info.values():
                valid_cols.extend(t["columns"].keys())

        for bad_col in invalid_columns:
            scored = []

            for col in valid_cols:
                score = similarity(bad_col.lower(), col.lower())
                if score > 0.5:
                    scored.append((col, score))

            scored = sorted(scored, key=lambda x: x[1], reverse=True)

            suggestions[bad_col] = [col for col, _ in scored[:3]]

        return suggestions
    
    def _build_schema_graph(self):
        graph = {}

        for table, info in self.schema_info.items():
            graph[table] = []

            for fk in info.get("foreign_keys", []):
                ref_table = fk["referred_table"]
                graph[table].append(ref_table)
                graph.setdefault(ref_table, []).append(table)

        return graph
    
    def _find_join_path(self, start, end):
        if start == end:
            return [start]

        visited = set()
        queue = deque([(start, [start])])

        while queue:
            current, path = queue.popleft()

            if current in visited:
                continue

            visited.add(current)

            for neighbor in self.schema_graph.get(current, []):
                if neighbor == end:
                    return path + [neighbor]

                queue.append((neighbor, path + [neighbor]))

        return None
    
    def _generate_join_clause(self, path):
        joins = []

        for i in range(len(path) - 1):
            t1 = path[i]
            t2 = path[i + 1]

            fk_found = False

            for fk in self.schema_info[t1].get("foreign_keys", []):
                if fk["referred_table"] == t2:
                    col1 = fk["constrained_columns"][0]
                    col2 = fk["referred_columns"][0]
                    joins.append(f"JOIN {t2} ON {t1}.{col1} = {t2}.{col2}")
                    fk_found = True
                    break

            if not fk_found:
                for fk in self.schema_info[t2].get("foreign_keys", []):
                    if fk["referred_table"] == t1:
                        col1 = fk["constrained_columns"][0]
                        col2 = fk["referred_columns"][0]
                        joins.append(f"JOIN {t2} ON {t2}.{col1} = {t1}.{col2}")
                        break

        return " ".join(joins)
    
    def _extract_tables_from_sql(self, sql):
        tables = re.findall(r"(FROM|JOIN)\s+(\w+)", sql, re.IGNORECASE)
        return list(set([t[1].lower() for t in tables]))
    
    def _fix_joins_using_graph(self, sql):
        tables = self._extract_tables_from_sql(sql)

        # 🔥 If only one table → do nothing
        if len(tables) <= 1:
            return sql

        # 🔥 If joins already exist → TRUST LLM (VERY IMPORTANT)
        if re.search(r"\bJOIN\b", sql, re.IGNORECASE):
            return sql

        # 🔥 Only build joins if missing
        base = tables[0]
        join_sql = f"FROM {base}"

        for t in tables[1:]:
            path = self._find_join_path(base, t)

            if path and len(path) > 1:
                joins = self._generate_join_clause(path)
                join_sql = f"{join_sql} {joins}"

        # 🔥 Replace ONLY FROM clause (not SELECT)
        sql = re.sub(r"FROM\s+\w+.*", join_sql, sql, flags=re.IGNORECASE)

        return sql
    
    def _validate_joins(self, sql: str) -> str:
        """
        Validate JOIN conditions using schema foreign keys
        """
        join_matches = re.findall(
            r"JOIN\s+(\w+)\s+ON\s+(\w+)\.(\w+)\s*=\s*(\w+)\.(\w+)",
            sql,
            re.IGNORECASE
        )

        for table2, t1_alias, col1, t2_alias, col2 in join_matches:
            table2 = table2.lower()
            col1 = col1.lower()
            col2 = col2.lower()

            valid = False

            # check FK relationships
            for t, info in self.schema_info.items():
                for fk in info.get("foreign_keys", []):
                    if (
                        fk["referred_table"] == table2 and
                        col1 in fk["constrained_columns"] and
                        col2 in fk["referred_columns"]
                    ):
                        valid = True

            if not valid:
                log.warning(f"❌ Invalid JOIN detected: {t1_alias}.{col1} = {t2_alias}.{col2}")

                # 🔥 fallback: rebuild joins using graph
                return self._fix_joins_using_graph(sql)

        return sql
    
    def _semantic_check(self, question: str, sql: str) -> bool:
        q = question.lower()
        s = sql.lower()

        # -----------------------
        # Aggregation intent
        # -----------------------
        if any(word in q for word in ["total", "sum", "revenue", "count"]):
            if not any(k in s for k in ["sum(", "count(", "avg("]):
                log.warning("❌ Missing aggregation for aggregation question")
                return False

        # -----------------------
        # Top / limit intent
        # -----------------------
        if any(word in q for word in ["top", "highest", "most"]):
            if "top" not in s and "order by" not in s:
                log.warning("❌ Missing TOP / ORDER BY for ranking query")
                return False

        # -----------------------
        # Time-based intent
        # -----------------------
        if any(word in q for word in ["last", "recent", "months", "days"]):
            if "date" not in s and "dateadd" not in s:
                log.warning("❌ Missing date filter for time-based query")
                return False

        return True

    def _is_in_schema_context(self, question: str, threshold: float = 1.5) -> bool:
        """
        Check if question is relevant to schema using vector similarity
        """

        docs = self.vector_store.similarity_search_with_score(question, k=3)

        if not docs:
            return False

        scores = [score for _, score in docs]

        best_score = min(scores)  # lower = more similar (FAISS)

        log.info(f"📊 Schema similarity score: {best_score}")

        return best_score < threshold
    
    def _keyword_schema_match(self, question: str) -> bool:
        q_words = set(re.findall(r"\w+", question.lower()))

        schema_words = set()

        for t, info in self.schema_info.items():
            schema_words.add(t.lower())
            schema_words.update([c.lower() for c in info["columns"].keys()])

        overlap = q_words & schema_words

        return len(overlap) > 0