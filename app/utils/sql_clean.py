# # app/utils/sql_clean.py
# import re

# def fix_common_sql_errors(sql: str) -> str:
#     """
#     Fix common LLM mistakes for SQL Server
#     """

#     # 🔥 Fix: WITH TOP N → SELECT TOP N
#     sql = re.sub(
#         r"^\s*WITH\s+TOP\s+(\d+)",
#         r"SELECT TOP \1",
#         sql,
#         flags=re.IGNORECASE
#     )

#     # 🔥 Fix: SELECT ... LIMIT n (handled later but double safety)
#     sql = re.sub(
#         r"LIMIT\s+(\d+)",
#         "",
#         sql,
#         flags=re.IGNORECASE
#     )

#     return sql


# def clean_llm_sql(sql: str) -> str:
#     # -----------------------------
#     # Basic cleanup
#     # -----------------------------
#     sql = sql.strip()
#     sql = sql.replace("<s>", "").replace("</s>", "").replace("#", "")

#     # 🔥 APPLY FIXES EARLY
#     sql = fix_common_sql_errors(sql)
#     sql = fix_broken_cte(sql)     # 👈 ADD THIS
#     sql = fix_table_names(sql)    # 👈 ADD THIS

#     # Normalize quoted identifiers to [col] for SQL Server
#     sql = re.sub(r"[`\"]([^`\"]+)[`\"]", r"[\1]", sql)

#     # --- Fix ORDER BY typos ---
#     sql = re.sub(r"\bO\w{0,5}\s*BY\b", "ORDER BY", sql, flags=re.IGNORECASE)
#     sql = re.sub(r"\bOder\s+BY\b", "ORDER BY", sql, flags=re.IGNORECASE)

#     # --- Remove NULLS LAST / FIRST ---
#     sql = re.sub(r"\s+NULLS\s+(LAST|FIRST)\b", "", sql, flags=re.IGNORECASE)

#     # --- ILIKE / IKE → LIKE ---
#     sql = re.sub(r"\bILIKE\b", "LIKE", sql, flags=re.IGNORECASE)
#     sql = re.sub(r"\bIKE\b", "LIKE", sql, flags=re.IGNORECASE)

#     # --- COLLATE fix ---
#     sql = re.sub(
#         r"COLLATE\s*\[([A-Za-z0-9_]+)\]",
#         r"COLLATE \1",
#         sql,
#         flags=re.IGNORECASE
#     )

#     # -----------------------------
#     # LIMIT → TOP conversion
#     # -----------------------------
#     m = re.search(r"\bLIMIT\s+(\d+)\b", sql, flags=re.IGNORECASE)
#     if m:
#         n = m.group(1)

#         # Remove LIMIT
#         sql = re.sub(r"\bLIMIT\s+\d+\b", "", sql, flags=re.IGNORECASE)

#         # Add TOP
#         sql = re.sub(
#             r"\bSELECT\b",
#             f"SELECT TOP {n}",
#             sql,
#             count=1,
#             flags=re.IGNORECASE,
#         )

#     # -----------------------------
#     # Final cleanup
#     # -----------------------------
#     sql = sql.strip(" ;")

#     # 🔥 Allow SELECT or WITH (CTEs)
#     m = re.search(
#         r"(SELECT|WITH|INSERT|UPDATE|DELETE)\s.+",
#         sql,
#         flags=re.IGNORECASE | re.DOTALL,
#     )

#     if not m:
#         raise ValueError(f"Invalid SQL generated: {sql!r}")

#     cleaned = m.group(0).strip()

#     return cleaned

# def fix_broken_cte(sql: str) -> str:
#     """
#     Fix invalid patterns like:
#     SELECT TOP 10 AS (SELECT ...) SELECT ... FROM top 10
#     """

#     # Detect this specific broken pattern
#     if re.search(r"SELECT\s+TOP\s+\d+\s+AS\s*\(", sql, re.IGNORECASE):
        
#         # Extract inner SELECT
#         inner_match = re.search(r"AS\s*\((SELECT.+)\)", sql, re.IGNORECASE | re.DOTALL)
        
#         if inner_match:
#             inner_query = inner_match.group(1)

#             # Extract TOP N
#             top_match = re.search(r"SELECT\s+TOP\s+(\d+)", sql, re.IGNORECASE)
#             top_n = top_match.group(1) if top_match else None

#             if top_n:
#                 # Inject TOP into inner query
#                 inner_query = re.sub(
#                     r"SELECT",
#                     f"SELECT TOP {top_n}",
#                     inner_query,
#                     count=1,
#                     flags=re.IGNORECASE
#                 )

#             return inner_query

#     return sql

# def fix_table_names(sql: str) -> str:
#     """
#     Fix common hallucinated table names
#     """
#     sql = re.sub(r"\bProjects\b", "Products", sql, flags=re.IGNORECASE)
#     return sql


# app/utils/sql_clean.py
# app/utils/sql_clean.py
import re


# -----------------------------
# DIALECT NORMALIZATION
# -----------------------------
def adapt_postgres_to_sqlserver(sql: str) -> str:
    # LIMIT → TOP
    m = re.search(r"\bLIMIT\s+(\d+)\b", sql, flags=re.IGNORECASE)
    if m:
        n = m.group(1)
        sql = re.sub(r"\bLIMIT\s+\d+\b", "", sql, flags=re.IGNORECASE)
        sql = re.sub(
            r"\bSELECT\b",
            f"SELECT TOP {n}",
            sql,
            count=1,
            flags=re.IGNORECASE,
        )

    # OFFSET → FETCH NEXT
    sql = re.sub(
        r"OFFSET\s+(\d+)\s+ROWS?\s+FETCH\s+NEXT\s+(\d+)\s+ROWS?\s+ONLY",
        r"OFFSET \1 ROWS FETCH NEXT \2 ROWS ONLY",
        sql,
        flags=re.IGNORECASE,
    )

    # TRUE/FALSE → 1/0
    sql = re.sub(r"\bTRUE\b", "1", sql, flags=re.IGNORECASE)
    sql = re.sub(r"\bFALSE\b", "0", sql, flags=re.IGNORECASE)

    # ILIKE → LIKE
    sql = re.sub(r"\bILIKE\b", "LIKE", sql, flags=re.IGNORECASE)

    # NOW() → GETDATE()
    sql = re.sub(r"\bNOW\(\)", "GETDATE()", sql, flags=re.IGNORECASE)
    sql = fix_interval_syntax(sql)

    return sql


# -----------------------------
# STRUCTURAL FIXES
# -----------------------------
def fix_common_sql_errors(sql: str) -> str:
    # WITH TOP → SELECT TOP
    sql = re.sub(
        r"^\s*WITH\s+TOP\s+(\d+)",
        r"SELECT TOP \1",
        sql,
        flags=re.IGNORECASE,
    )

    return sql


def fix_broken_cte(sql: str) -> str:
    """
    Fix patterns like:
    SELECT TOP 10 AS (SELECT ...) SELECT ... FROM top 10
    """
    if re.search(r"SELECT\s+TOP\s+\d+\s+AS\s*\(", sql, re.IGNORECASE):
        inner = re.search(
            r"AS\s*\((SELECT.+)\)",
            sql,
            re.IGNORECASE | re.DOTALL,
        )
        if inner:
            return inner.group(1)
    return sql


# -----------------------------
# SYNTAX NORMALIZATION
# -----------------------------
def normalize_syntax(sql: str) -> str:
    # Remove tokens
    sql = sql.replace("<s>", "").replace("</s>", "").replace("#", "")

    # Quotes → SQL Server style
    sql = re.sub(r"[`\"]([^`\"]+)[`\"]", r"[\1]", sql)

    # ORDER BY fixes
    sql = re.sub(r"\bO\w{0,5}\s*BY\b", "ORDER BY", sql, flags=re.IGNORECASE)
    sql = re.sub(r"\bOder\s+BY\b", "ORDER BY", sql, flags=re.IGNORECASE)

    # Remove NULLS FIRST/LAST
    sql = re.sub(r"\s+NULLS\s+(FIRST|LAST)", "", sql, flags=re.IGNORECASE)

    # 🔥 FIX COLLATE quotes (CRITICAL)
    sql = re.sub(
        r"COLLATE\s+'([A-Za-z0-9_]+)'",
        r"COLLATE \1",
        sql,
        flags=re.IGNORECASE
    )

    return sql


# -----------------------------
# VALIDATION
# -----------------------------
def validate_sql(sql: str) -> str:
    sql = sql.strip(" ;")

    m = re.search(
        r"(SELECT|WITH|INSERT|UPDATE|DELETE)\s.+",
        sql,
        flags=re.IGNORECASE | re.DOTALL,
    )

    if not m:
        raise ValueError(f"Invalid SQL generated: {sql!r}")

    return m.group(0).strip()


# -----------------------------
# MAIN PIPELINE (🔥 CORE)
# -----------------------------
def clean_llm_sql(sql: str) -> str:
    sql = sql.strip()

    # Step 1: Syntax normalization
    sql = normalize_syntax(sql)

    # Step 2: Structural fixes
    sql = fix_common_sql_errors(sql)
    sql = fix_broken_cte(sql)

    # Step 3: Dialect adaptation
    sql = adapt_postgres_to_sqlserver(sql)

    # Step 4: Final validation
    sql = validate_sql(sql)
    # keep only first query
    sql = sql.split(";")[0]
    return sql

# 🔥 FIX INTERVAL → DATEADD
def fix_interval_syntax(sql: str) -> str:
    """
    Convert:
    GETDATE() - interval '6 months'
    → DATEADD(MONTH, -6, GETDATE())
    """

    matches = re.findall(
        r"GETDATE\(\)\s*-\s*interval\s*'(\d+)\s*(month|months|day|days|year|years)'",
        sql,
        flags=re.IGNORECASE
    )

    for value, unit in matches:
        unit_map = {
            "month": "MONTH",
            "months": "MONTH",
            "day": "DAY",
            "days": "DAY",
            "year": "YEAR",
            "years": "YEAR"
        }

        sql_unit = unit_map.get(unit.lower(), "DAY")

        replacement = f"DATEADD({sql_unit}, -{value}, GETDATE())"

        sql = re.sub(
            r"GETDATE\(\)\s*-\s*interval\s*'\d+\s*\w+'",
            replacement,
            sql,
            flags=re.IGNORECASE
        )

    return sql