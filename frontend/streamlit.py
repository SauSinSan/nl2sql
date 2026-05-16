import streamlit as st
import requests
import json
import time
import pandas as pd


API_URL = "http://127.0.0.1:8000"  
st.set_page_config(page_title="Natural Language to SQL", layout="wide")
st.title("Natural Language to SQL (SQL Server)")

if "history" not in st.session_state:
    st.session_state.history = []

def call_api(endpoint, data=None, method="GET"):
    """Call the FastAPI backend"""
    try:
        if method == "GET":
            response = requests.get(f"{API_URL}/{endpoint}")
        else:  
            response = requests.post(f"{API_URL}/{endpoint}", json=data)
        
        response.raise_for_status()  
        return response.json()
    except requests.exceptions.RequestException as e:
        st.error(f"API Error: {str(e)}")
        return None

with st.sidebar:
    st.header("Database Schema")
    
    if "schema" not in st.session_state:
        schema_response = call_api("schema")
        if schema_response:
            st.session_state.schema = schema_response["tables"]
    
    if "schema" in st.session_state:
        for table_name, table_info in st.session_state.schema.items():
            with st.expander(f"📋 {table_name}"):
                st.subheader("Columns")
                columns_data = []
                for col_name, col_info in table_info["columns"].items():
                    columns_data.append({
                        "Column": col_name,
                        "Type": col_info["type"],
                        "Nullable": "✓" if col_info["nullable"] else "✗"
                    })
                st.table(pd.DataFrame(columns_data))
                
                if table_info["primary_key"]:
                    st.subheader("Primary Key")
                    st.write(", ".join(table_info["primary_key"]))
                
                if table_info["foreign_keys"]:
                    st.subheader("Foreign Keys")
                    for fk in table_info["foreign_keys"]:
                        st.write(f"{', '.join(fk['constrained_columns'])} → {fk['referred_table']}.{', '.join(fk['referred_columns'])}")

tab1, tab2, tab3 = st.tabs(["Generate & Execute", "Query History", "Advanced"])

with tab1:
    user_question = st.text_area("Ask your database a question:", height=100)
    
    col1, col2 = st.columns([1, 5])
    with col1:
        generate_button = st.button("Generate SQL Query", type="primary")
    with col2:
        if st.button("Generate SQL Only"):
            if user_question.strip():
                with st.spinner("Generating SQL..."):
                    response = call_api("generate-sql", {"question": user_question}, method="POST")
                    if response and "sql" in response:
                        st.code(response["sql"], language="sql")
                        st.session_state.history.append({
                            "question": user_question,
                            "sql": response.get("sql"),
                            "message": response.get("message"),
                            "executed": False,
                            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S")
                        })
            else:
                st.warning("Please enter a question.")
    
    if generate_button:
        if user_question.strip():
            try:
                with st.spinner("Generating and executing SQL..."):
                    response = call_api("generate", {"question": user_question}, method="POST")
                    
                    if response:
                        # -------------------------
                        # 🚫 OUT OF CONTEXT CASE
                        # -------------------------
                        if response.get("message"):
                            st.warning(f"🚫 {response['message']}")
                        
                        # -------------------------
                        # ✅ SQL DISPLAY (ONLY if exists)
                        # -------------------------
                        if response.get("sql"):
                            st.subheader("Generated SQL")
                            st.code(response["sql"], language="sql")
                        
                        # -------------------------
                        # 📊 RESULTS
                        # -------------------------
                        if response.get("results"):
                            st.subheader("Results")
                            st.dataframe(response["results"], use_container_width=True)
                        
                        elif response.get("sql"):  
                            # Only show "no rows" if SQL was actually executed
                            st.subheader("Results")
                            st.success("✅ Query executed successfully but returned no rows.")
            except Exception as e:
                st.error(f"❌ {e}")
        else:
            st.warning("Please enter a question.")

with tab2:
    if not st.session_state.history:
        st.info("No queries yet. Ask a question to get started!")
    else:
        for i, item in enumerate(reversed(st.session_state.history)):
            with st.expander(f"{item['timestamp']} - {item['question']}"):
                if item.get("message"):
                    st.warning(item["message"])

                if item.get("sql"):
                    st.code(item["sql"], language="sql")
                
                if item["executed"]:
                    if "results" in item and item["results"]:
                        st.dataframe(item["results"], use_container_width=True)
                    else:
                        st.info("Query returned no results")
                    
                    if "execution_time" in item:
                        st.caption(f"Execution time: {item['execution_time']:.2f} ms")
                else:
                    if st.button(f"Execute this query", key=f"exec_{i}"):
                        with st.spinner("Executing..."):
                            response = call_api("execute-sql", {"sql": item["sql"]}, method="POST")
                            if response and "results" in response:
                                st.dataframe(response["results"], use_container_width=True)
                                # Update history item
                                item["executed"] = True
                                item["results"] = response["results"]

with tab3:
    st.subheader("Query Analysis")
    
    custom_sql = st.text_area("Enter SQL query for analysis:", height=150)
    if st.button("Analyze Query"):
        if custom_sql.strip():
            with st.spinner("Analyzing query..."):
                response = call_api("analyze", {"sql": custom_sql}, method="POST")
                if response and "analysis" in response:
                    analysis = response["analysis"]
                    
                    col1, col2, col3 = st.columns(3)
                    with col1:
                        st.metric("Table Scans", analysis.get("table_scans", 0))
                    with col2:
                        st.metric("Index Scans", analysis.get("index_scans", 0))
                    with col3:
                        st.metric("Index Seeks", analysis.get("index_seeks", 0))
                    
                    if "suggestions" in analysis and analysis["suggestions"]:
                        st.subheader("Optimization Suggestions")
                        for suggestion in analysis["suggestions"]:
                            st.info(suggestion)
                    else:
                        st.success("No optimization suggestions - query looks good!")
        else:
            st.warning("Please enter an SQL query to analyze.")

st.divider()