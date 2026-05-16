import logging
import time
import traceback

from fastapi import FastAPI, HTTPException

from .agent import SQLRAGAgent
from .models import (
    QueryRequest,
    QueryResponse,
    EfficiencyRequest,
    EfficiencyResponse,
    SchemaResponse,
)
from .db import dispose_engine

# --------------------------------------------------
# Logging setup
# --------------------------------------------------
logging.basicConfig(level=logging.INFO)
log = logging.getLogger(__name__)

app = FastAPI(title="SQL RAG Agent API", version="1.0.0")

# --------------------------------------------------
# Initialize Agent (with safety)
# --------------------------------------------------
try:
    agent = SQLRAGAgent()
    log.info("✅ SQLRAGAgent initialized successfully")
except Exception as e:
    log.error("❌ Failed to initialize SQLRAGAgent")
    traceback.print_exc()
    agent = None  # Prevent crash at startup


# --------------------------------------------------
# Routes
# --------------------------------------------------

@app.get("/")
def root():
    return {"message": "SQL RAG Agent API is running"}


@app.get("/schema", response_model=SchemaResponse)
def schema():
    if agent is None:
        raise HTTPException(status_code=500, detail="Agent not initialized")
    return {"tables": agent.schema_info}


@app.post("/generate", response_model=QueryResponse)
def generate_and_execute(req: QueryRequest):
    if agent is None:
        raise HTTPException(status_code=500, detail="Agent not initialized")

    try:
        log.info(f"📥 Question received: {req.question}")

        # -------------------------------
        # STEP 1: Generate SQL
        # -------------------------------
        log.info("⚙️ Generating SQL...")

        try:
            sql = agent.generate_sql(req.question)

        except ValueError as e:
            # 🔥 HANDLE OUT OF CONTEXT HERE
            if str(e) == "OUT_OF_CONTEXT":
                log.warning("🚫 Out of schema question detected")

                return {
                    "sql": None,
                    "results": [],
                    "execution_time_ms": 0,
                    "message": "⚠️ Question is outside the database schema context"
                }

            raise e  # re-raise other errors

        if not sql:
            raise ValueError("Generated SQL is empty or None")

        log.info(f"🧾 Generated SQL: {sql}")

        # -------------------------------
        # STEP 2: Execute SQL
        # -------------------------------
        log.info("🛢 Executing SQL...")
        start = time.perf_counter()

        results = agent.execute_sql(sql)

        ms = (time.perf_counter() - start) * 1000.0

        log.info(f"✅ Query executed in {ms:.2f} ms")

        return {
            "sql": sql,
            "results": results,
            "execution_time_ms": round(ms, 2),
        }

    except Exception as e:
        log.error("❌ Error in /generate endpoint")
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/generate-sql")
def generate_sql_only(req: QueryRequest):
    if agent is None:
        raise HTTPException(status_code=500, detail="Agent not initialized")

    try:
        log.info(f"📥 SQL-only request: {req.question}")

        sql = agent.generate_sql(req.question)

        if not sql:
            raise ValueError("Generated SQL is empty or None")

        return {"sql": sql}

    except Exception as e:
        log.error("❌ Error in /generate-sql")
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/execute-sql")
def execute_sql_only(req: EfficiencyRequest):
    if agent is None:
        raise HTTPException(status_code=500, detail="Agent not initialized")

    try:
        log.info(f"🛢 Executing raw SQL: {req.sql}")

        results = agent.execute_sql(req.sql)

        return {"results": results}

    except Exception as e:
        log.error("❌ Error in /execute-sql")
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/analyze", response_model=EfficiencyResponse)
def analyze(req: EfficiencyRequest):
    if agent is None:
        raise HTTPException(status_code=500, detail="Agent not initialized")

    try:
        log.info(f"📊 Analyzing SQL: {req.sql}")

        analysis = agent.efficiency(req.sql)

        return {"analysis": analysis}

    except Exception as e:
        log.error("❌ Error in /analyze")
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))


# --------------------------------------------------
# Shutdown cleanup
# --------------------------------------------------
@app.on_event("shutdown")
def on_shutdown():
    log.info("🔻 Shutting down application...")
    dispose_engine()