# 🚀 NL2SQL: Schema-Constrained Self-Healing and Execution-Aware SQL Generation

An intelligent Natural Language to SQL (NL2SQL) system that converts plain English queries into accurate, schema-aware, and executable SQL statements using Large Language Models (LLMs), Retrieval-Augmented Generation (RAG), and deterministic validation techniques.

---

## 📌 Overview

Traditional NL2SQL systems often generate queries with:
- Invalid table or column references
- Ambiguous attribute mappings
- Incorrect joins
- SQL dialect mismatches
- Poor execution efficiency

This project addresses these challenges through a **multi-stage self-healing pipeline** that validates, repairs, and optimizes generated SQL before execution.

---

## ✨ Key Features

### 🔹 Retrieval-Augmented Generation (RAG)
- Dynamic schema introspection
- FAISS vector database
- Semantic schema retrieval
- Context-aware SQL generation

### 🔹 Schema-Constrained Self-Healing
- Automatic correction of invalid table names
- Automatic correction of invalid column names
- Schema validation before execution
- Prevention of unsafe SQL operations

### 🔹 Cross-Table Semantic Column Disambiguation
- Handles similar column names across tables
- Uses semantic similarity and schema relationships
- Reduces attribute ambiguity

### 🔹 Execution-Aware SQL Optimization
- Execution plan analysis
- Cost-aware query selection
- Join optimization
- Redundant operation removal

### 🔹 Robust Validation Pipeline
- SQL cleaning
- SQL Server dialect adaptation
- Foreign-key-based join correction
- Semantic validation
- Retry and self-correction mechanism

---

# 🏗️ System Architecture

```
Natural Language Query
            │
            ▼
    Schema Retrieval
            │
            ▼
     RAG Context Builder
            │
            ▼
      LLM SQL Generator
            │
            ▼
 Schema-Constrained Repair
            │
            ▼
 Semantic Column Mapping
            │
            ▼
 Execution Plan Optimizer
            │
            ▼
      SQL Validation
            │
            ▼
      SQL Execution
            │
            ▼
          Results
```

---

# 🛠 Tech Stack

| Component | Technology |
|----------|-------------|
| Language Model | Ollama + SQLCoder |
| Backend | FastAPI |
| Frontend | Streamlit |
| Vector Store | FAISS |
| Embeddings | Sentence Transformers |
| Database | Microsoft SQL Server |
| ORM | SQLAlchemy |
| Validation | Pydantic |
| Similarity Matching | Levenshtein Distance |
| Language | Python |

---

# 📂 Project Structure

```
nl2sql/
│
├── app/
│   ├── api.py
│   ├── agent.py
│   ├── config.py
│   ├── db.py
│   ├── models.py
│   ├── schema_introspect.py
│   │
│   ├── rag/
│   │   ├── embeddings.py
│   │   ├── prompt.py
│   │   └── vectorstore.py
│   │
│   └── utils/
│       ├── similarity.py
│       └── sql_clean.py
│
├── frontend/
│   └── streamlit.py
│
├── requirements.txt
└── README.md
```

---

# ⚙️ Installation

## Clone Repository

```bash
git clone https://github.com/SauSinSan/nl2sql.git
cd nl2sql
```

## Create Virtual Environment

```bash
python -m venv venv
```

Activate:

Windows

```bash
venv\Scripts\activate
```

Linux/Mac

```bash
source venv/bin/activate
```

## Install Dependencies

```bash
pip install -r requirements.txt
```

---

# ▶️ Running the Project

## Start FastAPI Backend

```bash
uvicorn app.api:app --reload
```

Backend:

```
http://127.0.0.1:8000
```

Swagger Docs:

```
http://127.0.0.1:8000/docs
```

---

## Start Streamlit Frontend

```bash
streamlit run frontend/streamlit.py
```

---

# 🔄 Workflow

1. User enters a natural language question.
2. Database schema is retrieved.
3. FAISS retrieves relevant schema context.
4. LLM generates candidate SQL.
5. SQL cleaning module fixes syntax issues.
6. Schema validator repairs invalid references.
7. Join graph corrects missing joins.
8. Semantic validator verifies query intent.
9. Execution plan optimizer ranks queries.
10. Best SQL is executed and returned.

---

# 🧠 Example

### Input

```
Show the top 5 students with highest GPA
```

### Generated SQL

```sql
SELECT TOP 5 StudentName, GPA
FROM Students
ORDER BY GPA DESC;
```

---

# 🔒 Safety Features

- Schema-aware validation
- SQL injection prevention
- Unsafe operation blocking
- Invalid query repair
- Controlled execution pipeline

---

# 📈 Research Contributions

This project introduces:

- Schema-Constrained Self-Healing SQL Repair
- Cross-Table Semantic Column Disambiguation
- Execution Plan-Guided SQL Optimization
- Deterministic SQL Validation
- Enterprise-Scale NL2SQL Pipeline

---

# 🎯 Applications

- Business Intelligence
- Enterprise Databases
- Decision Support Systems
- Automated Reporting
- Data Analytics Platforms
- Natural Language Database Interfaces

---

# 🚀 Future Enhancements

- Multi-turn conversational SQL
- Fine-tuned domain-specific LLM
- Multi-database support
- Persistent vector store
- Query caching
- Role-based access control
- Cloud deployment

---

# 📚 Reference

This implementation is based on advanced research in:
- Retrieval-Augmented Generation (RAG)
- Large Language Models
- Natural Language Processing
- Database Systems
- Semantic Search
- Query Optimization

---

# 👨‍💻 Author

**Saurabh SS**

M.Tech CSE (AI & ML)

Specialization:
- Artificial Intelligence
- Machine Learning
- Natural Language Processing
- Retrieval-Augmented Generation
- Database Systems
- Generative AI

---

## ⭐ If you found this project useful, consider giving it a star!
