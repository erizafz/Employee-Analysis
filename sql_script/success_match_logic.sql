WITH 
-- 1️⃣ Performance rating 
-- menghitung rata-rata 2021–2024 untuk mengisi nilai kosong tahun 2025
perf_avg AS (
    SELECT 
        employee_id,
        CEIL(AVG(rating)) AS avg_rating
    FROM performance_yearly
    WHERE year BETWEEN 2021 AND 2024
    GROUP BY employee_id
),
perf_2025 AS (
    SELECT 
        p.employee_id,
        COALESCE(p.rating, pa.avg_rating) AS rating
    FROM performance_yearly p
    LEFT JOIN perf_avg pa ON pa.employee_id = p.employee_id
    WHERE p.year = 2025
),

-- 2️⃣ Competency score
-- menghitung rata-rata 2021–2024 untuk mengisi nilai kosong 2025
comp_avg AS (
    SELECT 
        employee_id,
        CEIL(AVG(score)) AS avg_score
    FROM competencies_yearly
    WHERE year BETWEEN 2021 AND 2024
    GROUP BY employee_id
),
comp_2025 AS (
    SELECT 
        c.employee_id,
        c.pillar_code,
        COALESCE(c.score, ca.avg_score) AS score
    FROM competencies_yearly c
    LEFT JOIN comp_avg ca ON ca.employee_id = c.employee_id
    WHERE c.year = 2025
),
comp_with_pillar AS (
    SELECT 
        c.employee_id,
        p.pillar_label AS tv,
        c.score
    FROM comp_2025 c
    LEFT JOIN dim_competency_pillars p ON c.pillar_code = p.pillar_code
),

-- 3️⃣ DISC tags 
disc_map AS (
    SELECT 'D' AS code, 'Dominance' AS subtest UNION ALL
    SELECT 'I', 'Influence' UNION ALL
    SELECT 'S', 'Steadiness' UNION ALL
    SELECT 'C', 'Compliance'
),
disc_subtests AS (
    SELECT "Sub-test" AS subtest 
    FROM "TV_TGV"
    WHERE "Test as Talent Variable (TV)" = 'DISC'
),
psych_disc AS (
    SELECT 
        ps.employee_id,
        ds.subtest AS tv,
        CASE 
            WHEN ps.disc ILIKE '%' || dm.code || '%' 
                 AND dm.subtest = ds.subtest
            THEN 100 
            ELSE 0 
        END AS score
    FROM profiles_psych ps
    CROSS JOIN disc_subtests ds
    LEFT JOIN disc_map dm ON dm.subtest = ds.subtest
),

-- 4️⃣ MBTI tags
mbti_map AS (
    SELECT 'E' AS code, 'Extraversion' AS subtest UNION ALL
    SELECT 'I', 'Introversion' UNION ALL
    SELECT 'S', 'Sensing' UNION ALL
    SELECT 'N', 'Intuition' UNION ALL
    SELECT 'T', 'Thinking' UNION ALL
    SELECT 'F', 'Feeling' UNION ALL
    SELECT 'J', 'Judging' UNION ALL
    SELECT 'P', 'Perceiving'
),

mbti_subtests AS (
    SELECT "Sub-test" AS subtest
    FROM "TV_TGV"
    WHERE "Test as Talent Variable (TV)" = 'MBTI'
),

psych_mbti AS (
    SELECT 
        ps.employee_id,
        ms.subtest AS tv,
        CASE 
            WHEN ps.mbti ILIKE '%' || mm.code || '%' 
                 AND mm.subtest = ms.subtest
            THEN 100 
            ELSE 0 
        END AS score
    FROM profiles_psych ps
    CROSS JOIN mbti_subtests ms
    LEFT JOIN mbti_map mm ON mm.subtest = ms.subtest
),

-- 5️⃣ Gabung semua aspek psikologis
psych_score AS (
    SELECT 
        employee_id,
        tv,
        score
    FROM profiles_psych ps
    CROSS JOIN LATERAL (
        VALUES
            ('Pauli', ps.pauli),
            ('Faxtor', ps.faxtor),
            ('IQ', ps.iq),
            ('GTQ', ps.gtq),
            ('TIKI', ps.tiki)
    ) AS v(tv, score)
),

-- 6️⃣ PAPI scores pivot (satu baris per employee)
papi AS (
    SELECT 
        employee_id,
        scale_code AS tv,
        score
    FROM papi_scores
),

-- 7️⃣ Strengths
strength_subtests AS (
    SELECT "Sub-test" AS theme 
    FROM "TV_TGV"
    WHERE "Test as Talent Variable (TV)" = 'CliftonStrengths'
),
clifton_strengths AS (
    SELECT 
        e.employee_id,
        s.theme AS tv,
        st.rank AS score
    FROM employees e
    CROSS JOIN strength_subtests s
    LEFT JOIN strengths st ON st.employee_id = e.employee_id AND st.theme = s.theme
),

-- 8️⃣ Gabungkan semua tv
final_union AS (
    SELECT * FROM comp_with_pillar
    UNION ALL
    SELECT * FROM psych_disc
    UNION ALL
    SELECT * FROM psych_mbti
    UNION ALL
    SELECT * FROM psych_score
    UNION ALL
    SELECT * FROM papi
    UNION ALL
    SELECT * FROM clifton_strengths
),


final AS (
    SELECT 
        t.employee_id,
        t.tv,
        t.score,
        COALESCE(g."Talent Group Variable (TGV)", 'competency') AS tgv,
        g."Note"
    FROM final_union t
    LEFT JOIN "TV_TGV" g ON g."Sub-test" = t.tv
),

-- 1️⃣ BASELINE AGGREGATION: median benchmark per TV
benchmark_baseline AS (
    SELECT 
        f.tv,
        CASE 
            WHEN t."Test as Talent Variable (TV)" IN ('MBTI', 'DISC') THEN 100
            ELSE PERCENTILE_CONT(0.5) 
                 WITHIN GROUP (ORDER BY f.score::numeric)
        END AS benchmark_score
    FROM final f
    JOIN perf_2025 p 
        ON f.employee_id = p.employee_id
    LEFT JOIN "TV_TGV" t 
        ON t."Sub-test" = f.tv
    WHERE p.rating = 5
    GROUP BY f.tv, t."Test as Talent Variable (TV)"
),

-- 2️⃣ TV MATCH RATE (Employee × TV)
tv_match AS (
    SELECT 
        a.employee_id,
        a.tv,
        a.score AS user_score,
        b.benchmark_score,
        a.tgv,
        a."Note",
        CASE 
            WHEN a.score IS NULL OR b.benchmark_score IS NULL THEN NULL
            WHEN a."Note" = 'Inverse Scale' THEN 
                ((2 * b.benchmark_score - a.score::numeric) / b.benchmark_score) * 100
            ELSE (a.score::numeric / b.benchmark_score) * 100           
        END AS tv_match_rate
    FROM final a
    LEFT JOIN benchmark_baseline b ON a.tv = b.tv
),

-- 3️⃣ TGV MATCH RATE (Employee × TGV)
tgv_match AS (
    SELECT 
        employee_id,
        tgv,
        AVG(tv_match_rate) AS tgv_match_rate
    FROM tv_match
    GROUP BY employee_id, tgv
),

-- 4️⃣ FINAL MATCH RATE (Employee)
final_match AS (
    SELECT 
        employee_id,
        SUM(
            tgv_match_rate * 
            CASE 
                WHEN tgv = 'competency' THEN 0.96 
                ELSE 0.04 
            END
        ) AS final_match_rate
    FROM tgv_match
    GROUP BY employee_id
),
top_tgv AS (
    SELECT DISTINCT ON (employee_id)
        employee_id,
        tgv,
        tgv_match_rate
    FROM tgv_match
    ORDER BY employee_id, tgv_match_rate DESC
),
top_tv AS (
    SELECT DISTINCT ON (employee_id)
        employee_id,
        tv,
        tv_match_rate
    FROM tv_match
    ORDER BY employee_id, tv_match_rate DESC
),
table_final AS (
    SELECT 
        e.employee_id,
        e.fullname,
        p.name AS role,
        v.name AS division,
        d.name AS department,
        g.name AS grade,
        ROUND(fm.final_match_rate::numeric,0) AS match_rate,
        tt.tgv AS top_tgv,
        tvv.tv AS top_tv,
        CASE 
            WHEN r.rating = 5 THEN 1
            ELSE 0
        END AS benchmark 
    FROM final_match fm
    JOIN employees e ON e.employee_id = fm.employee_id
    LEFT JOIN dim_positions p ON e.position_id = p.position_id
    LEFT JOIN dim_divisions v ON e.division_id = v.division_id
    LEFT JOIN dim_departments d ON e.department_id = d.department_id
    LEFT JOIN dim_grades g ON e.grade_id = g.grade_id
    LEFT JOIN top_tgv tt ON tt.employee_id = e.employee_id
    LEFT JOIN top_tv tvv ON tvv.employee_id = e.employee_id
    LEFT JOIN perf_2025 r ON r.employee_id = e.employee_id
)

