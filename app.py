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
st.write("Input data in Talent Input and run button 'Analysis' to get Generate AI Job Profile and analysis of employees")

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

    st.subheader("📊 Benchmark Results")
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
    plt.figure(figsize=(8, 5))
    sns.barplot(data=df_tgv_summary, x='tgv', y='tgv_match_rate', hue='category')
    plt.title('TGV Match Rate: Benchmark vs Selected Employees')
    plt.ylabel('Match Rate (%)')
    plt.xlabel('Talent Group Variable (TGV)')
    plt.xticks(rotation=45)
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

# ################### Bagian AI ################
# # ==========================================
# # Step 3: AI Talent Match Dashboard
# # ==========================================

# import streamlit as st
# import pandas as pd
# import numpy as np
# from sqlalchemy import create_engine
# import plotly.express as px
# import plotly.graph_objects as go
# import openai

# # ==========================================
# # 1️⃣ CONFIGURATIONS
# # ==========================================
# st.set_page_config(page_title="Talent Match Intelligence", layout="wide")


# # ==========================================
# # 2️⃣ PAGE HEADER
# # ==========================================
# st.title("🎯 Talent Match Intelligence Dashboard")
# st.markdown("""
# Dashboard ini membantu mengidentifikasi **pola kesuksesan karyawan** dan menghitung 
# **match rate** kandidat terhadap benchmark performa tinggi.
# """)

# # ==========================================
# # 3️⃣ USER INPUTS
# # ==========================================
# st.sidebar.header("🧩 Job Parameters")

# role_name = st.sidebar.text_input("Role Name", "Data Analyst")
# job_level = st.sidebar.selectbox("Job Level", ["Junior", "Middle", "Senior"], index=1)
# role_purpose = st.sidebar.text_area("Role Purpose", "Analyze and visualize company data to support strategic decisions.")

# benchmark_ids = st.sidebar.text_input("Benchmark Employee IDs (comma separated)", "312,335,175")
# benchmark_list = [x.strip() for x in benchmark_ids.split(",") if x.strip()]

# # Button to trigger refresh
# run_analysis = st.sidebar.button("Run Talent Match Analysis")

# # ==========================================
# # 4️⃣ LOAD SQL LOGIC
# # ==========================================
# def run_match_query(benchmark_ids):
#     with open("sql_script/success_match_logic.sql", "r") as f:
#         sql = f.read()
#     # Replace placeholder
#     sql = sql.replace(":benchmark_ids", "(" + ",".join(benchmark_ids) + ")")
#     df = get_table(sql)
#     return df

# if run_analysis:
#     with st.spinner("Running SQL Talent Match Analysis..."):
#         df_match = run_match_query(benchmark_list)

#     st.success("✅ Analysis Completed!")
#     st.subheader("📊 Ranked Candidate Match Results")
#     st.dataframe(df_match)

#     # ==========================================
#     # 5️⃣ VISUALIZATIONS
#     # ==========================================

#     # 1. Final Match Rate Distribution
#     fig1 = px.histogram(df_match, x="final_match_rate", nbins=20, title="Final Match Rate Distribution", color_discrete_sequence=["#2E86AB"])
#     st.plotly_chart(fig1, use_container_width=True)

#     # 2. Top 10 Candidates
#     top10 = df_match.sort_values("final_match_rate", ascending=False).head(10)
#     fig2 = px.bar(top10, x="fullname", y="final_match_rate", color="final_match_rate",
#                   title="Top 10 Candidates by Match Rate", color_continuous_scale="Blues")
#     st.plotly_chart(fig2, use_container_width=True)

#     # 3. Radar Chart for Top 1 Candidate
#     st.subheader("🧭 Radar Chart - Talent Variable Match")
#     top_candidate = df_match.iloc[0]
#     tgv_details = pd.DataFrame(top_candidate["tgv_details"])
#     categories = tgv_details["tgv_name"].tolist()
#     values = tgv_details["tgv_match_rate"].tolist()
#     values += values[:1]
#     categories += categories[:1]
#     angles = np.linspace(0, 2*np.pi, len(categories))

#     radar_fig = go.Figure()
#     radar_fig.add_trace(go.Scatterpolar(
#         r=values,
#         theta=categories,
#         fill='toself',
#         name=top_candidate["fullname"]
#     ))
#     radar_fig.update_layout(
#         polar=dict(radialaxis=dict(visible=True, range=[0, 100])),
#         title=f"Talent Group Match - {top_candidate['fullname']}"
#     )
#     st.plotly_chart(radar_fig, use_container_width=True)

#     # ==========================================
#     # 6️⃣ AI-GENERATED JOB PROFILE
#     # ==========================================
#     st.subheader("🤖 AI-Generated Job Profile")

#     prompt = f"""
#     Create a professional job description for role: {role_name}, level: {job_level}.
#     Role purpose: {role_purpose}.
#     Highlight the required competencies, behavioral traits, and cognitive strengths
#     based on top performer benchmarks.
#     """
#     OPENAI_API_KEY = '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'
#     openai.api_key = st.secrets["OPENAI_API_KEY"]  # set this in Streamlit Cloud or local secrets.toml

#     with st.spinner("Generating job profile using AI..."):
#         response = openai.ChatCompletion.create(
#             model="gpt-4o-mini",
#             messages=[
#                 {"role": "system", "content": "You are an HR analyst specialized in competency modeling."},
#                 {"role": "user", "content": prompt}
#             ],
#             temperature=0.6,
#             max_tokens=500
#         )

#     ai_text = response["choices"][0]["message"]["content"]
#     st.markdown(ai_text)

#     # ==========================================
#     # 7️⃣ SUMMARY INSIGHT
#     # ==========================================
#     st.subheader("📈 Summary Insights")
#     st.markdown(f"""
#     - **Top Candidate:** {top_candidate['fullname']}  
#     - **Overall Match:** {top_candidate['final_match_rate']}%  
#     - **Strongest TGV:** {tgv_details.loc[tgv_details['tgv_match_rate'].idxmax(), 'tgv_name']}  
#     - **Development Area:** {tgv_details.loc[tgv_details['tgv_match_rate'].idxmin(), 'tgv_name']}
#     """)

# else:
#     st.info("Masukkan parameter di sidebar dan klik **Run Talent Match Analysis** untuk memulai.")

