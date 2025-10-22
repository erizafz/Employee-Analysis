from supabase import create_client
import pandas as pd
import streamlit as st
import ollama
import numpy as np

# Connect Supabase
url = "https://rusevdzoamkihiitwkmm.supabase.co"
key = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6InJ1c2V2ZHpvYW1raWhpaXR3a21tIiwicm9sZSI6ImFub24iLCJpYXQiOjE3NjA2OTQ4OTYsImV4cCI6MjA3NjI3MDg5Nn0.DTfBOaE_QuqVQjGquPq_J8JcDWuwdIR1XWeMbL-0odE"

supabase = create_client(url, key)

def get_table(sql_query):
    response = supabase.rpc("run_sql", {"sql": sql_query}).execute()
    data = response.data[0]['result']
    return pd.DataFrame(data)

st.set_page_config(page_title="Employee Analysis", layout="wide")

st.title("Employee Analysis")
st.write("Input data in the Talent Input and press the 'Analysis' button to generate the AI Job Profile "
"and analysis of employees based on the job role and employee ID entered, comparing them to high-performing employees.")

# --- Sidebar Inputs ---
st.sidebar.header("Talent Inputs")

# Ambil data dari Supabase
roles = supabase.table("dim_positions").select("name").execute().data
levels = supabase.table("dim_grades").select("name").execute().data

# Ubah hasil query ke list
role_options = [r["name"] for r in roles]
level_options = [l["name"] for l in levels]

# --- Sidebar Pilihan ---
role_name = st.sidebar.selectbox("Role", role_options)
job_level = st.sidebar.selectbox("Job level", level_options)
role_purpose = st.sidebar.text_area("Role purpose")

# Mengambil employee id berdasarkan role yang dipilih dan bukan employee dengan rating 5
sql_employee_options = f"""
SELECT e.employee_id
FROM employees e
JOIN dim_positions p ON e.position_id = p.position_id
LEFT JOIN performance_yearly py ON e.employee_id = py.employee_id
WHERE p.name = '{role_name}'
  AND (py.rating IS NULL OR py.rating != 5)
GROUP BY e.employee_id
ORDER BY e.employee_id
"""

df_employees = get_table(sql_employee_options)
employee_options = df_employees['employee_id'].tolist()


selected_ids = st.sidebar.multiselect("Selected Employee IDs", employee_options)


if st.sidebar.button("Analysis"):
    with open("sql_script/success_match_logic.sql", "r", encoding="utf-8") as f:
        sql_query = f.read()

    selected_ids_str = ', '.join([f"'{x}'" for x in selected_ids])

    query_main = f"""{sql_query} SELECT * FROM table_final
                WHERE benchmark = 1  AND role = '{role_name}'
                OR employee_id IN ({selected_ids_str})
                ORDER BY match_rate DESC"""
    df_main = get_table(query_main)

    st.subheader("📊 Results")
    st.write("This table contains employees with a rating of 5 and previously selected employees. " \
    "The match_rate indicates the comparison value between the performance of the employee and " \
    "the median of high-performing employees.")
    st.dataframe(df_main)

    # ============== Visualisasi ============== #
    query_viz = f"""{sql_query}     SELECT * FROM tgv_match
        WHERE employee_id IN (
        SELECT employee_id FROM table_final
        WHERE (benchmark = 1 AND role = '{role_name}')
           OR employee_id IN ({selected_ids_str}))"""

    df_tgv = get_table(query_viz)

    ## Bar Plot
    # Gabungkan kategori benchmark
    df_tgv['category'] = df_tgv['employee_id'].isin(
        df_main.loc[df_main['benchmark'] == 1, 'employee_id']
    ).map({True: 'Benchmark (Rating 5)', False: 'Selected Employee'})

    # Agregasi rata-rata TGV per kategori
    df_tgv_summary = df_tgv.groupby(['tgv', 'category'])['tgv_match_rate'].mean().reset_index()

    import matplotlib.pyplot as plt
    import seaborn as sns
    # Plot
    plt.figure(figsize=(12, 5))
    sns.barplot(data=df_tgv_summary, x='tgv', y='tgv_match_rate', hue='category')
    plt.title('TGV Match Rate: Benchmark vs Selected Employees')
    plt.ylabel('Match Rate (%)')
    plt.xlabel('Talent Group Variable (TGV)')
    plt.xticks(rotation=75)
    st.pyplot(plt)

    st.write("")
    st.write("")
    st.write("")
    st.write("")

    ## Radar
    benchmark_id = df_main.loc[df_main['benchmark'] == 1, 'employee_id'].iloc[0]
    employee_id = selected_ids[0] if selected_ids else None

    if employee_id:
        tgv_bench = df_tgv[df_tgv['employee_id'] == benchmark_id].set_index('tgv')['tgv_match_rate']
        tgv_emp = df_tgv[df_tgv['employee_id'] == employee_id].set_index('tgv')['tgv_match_rate']

        categories = list(tgv_bench.index)
        N = len(categories)

        values_bench = tgv_bench.values.tolist()
        values_emp = tgv_emp.reindex(categories).values.tolist()

        # Buat radar
        angles = np.linspace(0, 2*np.pi, N, endpoint=False).tolist()
        values_bench += values_bench[:1]
        values_emp += values_emp[:1]
        angles += angles[:1]

        fig, ax = plt.subplots(figsize=(6, 6), subplot_kw=dict(polar=True))
        ax.plot(angles, values_bench, linewidth=2, label='Benchmark')
        ax.fill(angles, values_bench, alpha=0.25)
        ax.plot(angles, values_emp, linewidth=2, linestyle='dashed', label='Selected Employee')
        ax.fill(angles, values_emp, alpha=0.25)
        ax.set_xticks(angles[:-1])
        ax.set_xticklabels(categories)
        plt.title('Radar Chart: TGV Benchmark vs Employee')
        ax.legend(loc='upper right')
        st.pyplot(fig)


    # --- Generate AI job profile ---
    prompt = f"""
    You are an expert HR analyst. Based on this job information:
    Role name: {role_name}
    Job level: {job_level}
    Role purpose: {role_purpose}
    Top competencies from benchmark data: {', '.join(df_main['top_tgv'].dropna().unique()[:5])}
    Generate the following in detail:

    1. Job requirements
    - Include technical tools and frameworks relevant to the role.
    - Mention analytical methods, modeling techniques, and best practices where applicable.
    - Highlight soft skills, communication, and stakeholder management.

    2. Job description
    - Summarize the role purpose and responsibilities.
    - Show how the role applies the required skills and competencies in day-to-day work.

    3. Key competencies expected
    - List specific skills, technologies, and tools the candidate should master.
    - Format as numbered list for clarity."""


    # 🔹 Panggil model LLM lokal
    response = ollama.chat(
        model="mistral",
        messages=[{"role": "user", "content": prompt}]
    )

    st.markdown("## AI-Generated Job Profile")
    st.write(response["message"]["content"])