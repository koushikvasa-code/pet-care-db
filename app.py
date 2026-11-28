from datetime import date, datetime
import pandas as pd
import streamlit as st
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

st.set_page_config(
    page_title="Paws & Care | Adoption & Vet Portal",
    page_icon="🐾",
    layout="wide",
    initial_sidebar_state="expanded",
)

# --- CUSTOM CSS FOR REAL-SITE STYLING ---
st.markdown(
    """
    <style>
        .block-container { padding-top: 1.5rem; padding-bottom: 2rem; }
        .hero {
            background: linear-gradient(135deg, #0F766E 0%, #115E59 100%);
            padding: 1.8rem 2.2rem;
            border-radius: 16px;
            color: white;
            margin-bottom: 1.5rem;
            box-shadow: 0 4px 14px rgba(15, 118, 110, 0.18);
        }
        .hero h1 { color: white; margin: 0; font-size: 2rem; font-weight: 700; }
        .hero p { color: #CCFBF1; margin: 0.4rem 0 0 0; font-size: 1rem; }

        .pet-card {
            background: #FFFFFF;
            border: 1px solid #E2E8F0;
            border-radius: 14px;
            padding: 1.2rem;
            margin-bottom: 1rem;
            box-shadow: 0 2px 6px rgba(15, 23, 42, 0.04);
            transition: transform 0.15s ease, box-shadow 0.15s ease;
        }
        .pet-card:hover {
            transform: translateY(-2px);
            box-shadow: 0 6px 16px rgba(15, 23, 42, 0.08);
        }
        .pet-title { font-size: 1.15rem; font-weight: 700; color: #0F172A; margin-bottom: 0.25rem; }
        .pet-meta { font-size: 0.88rem; color: #475569; margin-bottom: 0.65rem; }
        .badge {
            display: inline-block;
            padding: 0.2rem 0.6rem;
            border-radius: 999px;
            font-size: 0.75rem;
            font-weight: 600;
            margin-right: 0.35rem;
        }
        .badge-green { background: #DCFCE7; color: #166534; }
        .badge-amber { background: #FEF3C7; color: #92400E; }
        .badge-gray  { background: #F1F5F9; color: #475569; }
        .badge-teal  { background: #CCFBF1; color: #115E59; }
    </style>
    """,
    unsafe_allow_html=True,
)

# --- SIDEBAR: CONNECTION & NAVIGATION ---
with st.sidebar:
    st.markdown("## 🐾 Paws & Care")
    st.caption("Pet Adoption & Veterinary Management")
    st.divider()

    password = st.text_input("MySQL Root Password", type="password", placeholder="Enter DB password")
    if not password:
        st.info("Enter your MySQL password to connect to `pet_care_db`.")
        st.stop()

    page = st.radio(
        "Navigation",
        [
            "Adoptable Pets",
            "Applications & Adoptions",
            "Vet Clinic & Pharmacy",
            "Shelter Analytics",
        ],
    )
    st.divider()
    st.caption("Connected to local MySQL (`pet_care_db`)")


@st.cache_resource
def get_engine(pw: str):
    db_url = URL.create(
        "mysql+mysqlconnector",
        username="root",
        password=pw,
        host="localhost",
        database="pet_care_db",
    )
    return create_engine(db_url)


engine = get_engine(password)

try:
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
except Exception as e:
    st.error(f"Database connection failed: {e}")
    st.stop()


# --- HELPER: TOP KPI BAR ---
def render_kpis():
    with engine.connect() as conn:
        avail = conn.execute(text("SELECT COUNT(*) FROM animals WHERE status LIKE '%Available%'")).scalar_one()
        pending = conn.execute(text("SELECT COUNT(*) FROM adoption_applications WHERE status = 'Pending'")).scalar_one()
        adoptions = conn.execute(text("SELECT COUNT(*) FROM adoptions")).scalar_one()
        low_stock = conn.execute(text("SELECT COUNT(*) FROM medications WHERE stock_qty <= reorder_level")).scalar_one()

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Available Pets", f"{avail:,}")
    c2.metric("Pending Applications", f"{pending:,}")
    c3.metric("Completed Adoptions", f"{adoptions:,}")
    c4.metric("Low-Stock Meds", f"{low_stock}", delta="Reorder needed" if low_stock > 0 else "Stock healthy", delta_color="inverse")


# =====================================================================
# PAGE 1: ADOPTABLE PETS (CARD GRID)
# =====================================================================
if page == "Adoptable Pets":
    st.markdown(
        """
        <div class="hero">
            <h1>Find Your Next Companion</h1>
            <p>Browse currently available shelter animals with live vaccination and shelter status.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )
    render_kpis()
    st.divider()

    with engine.connect() as conn:
        df_pets = pd.read_sql(
            text("""
                WITH LatestVac AS (
                    SELECT vaccination_id, animal_id, vaccine_name, next_due_date,
                           ROW_NUMBER() OVER (PARTITION BY animal_id ORDER BY date_administered DESC) AS rn
                    FROM vaccinations
                )
                SELECT a.animal_id,
                       COALESCE(a.name, 'Unnamed Pet') AS name,
                       COALESCE(t.type_name, 'Other') AS type_name,
                       COALESCE(b.breed_name, 'Mixed Breed') AS breed_name,
                       COALESCE(a.sex, 'Unknown') AS sex,
                       COALESCE(a.life_stage, 'Unknown') AS life_stage,
                       COALESCE(s.name, 'Main Shelter') AS shelter,
                       CASE
                           WHEN v.vaccination_id IS NULL THEN 'Never vaccinated'
                           WHEN v.next_due_date < CURDATE() THEN 'Overdue'
                           ELSE 'Up to date'
                       END AS vaccine_status
                FROM animals a
                LEFT JOIN animal_types t ON t.type_id = a.type_id
                LEFT JOIN breeds b ON b.breed_id = a.breed_id
                LEFT JOIN shelters s ON s.shelter_id = a.shelter_id
                LEFT JOIN LatestVac v ON v.animal_id = a.animal_id AND v.rn = 1
                WHERE a.status LIKE '%Available%'
                ORDER BY a.animal_id
            """),
            conn,
        )

    # Search & filter bar
    f1, f2, f3 = st.columns([2, 1, 1])
    search = f1.text_input("Search by name or breed", placeholder="e.g., Labrador, Cat, Rosemary...")
    pet_types = ["All"] + sorted(df_pets["type_name"].unique().tolist())
    sel_type = f2.selectbox("Animal Type", pet_types)
    sel_vac = f3.selectbox("Vaccination Status", ["All", "Up to date", "Overdue", "Never vaccinated"])

    filtered = df_pets.copy()
    if search:
        mask = (
            filtered["name"].str.contains(search, case=False, na=False)
            | filtered["breed_name"].str.contains(search, case=False, na=False)
        )
        filtered = filtered[mask]
    if sel_type != "All":
        filtered = filtered[filtered["type_name"] == sel_type]
    if sel_vac != "All":
        filtered = filtered[filtered["vaccine_status"] == sel_vac]

    st.caption(f"Showing {min(len(filtered), 24)} of {len(filtered)} available animals")

    # 3-column card grid
    cols = st.columns(3)
    for idx, row in filtered.head(24).reset_index(drop=True).iterrows():
        vac_class = (
            "badge-green" if row["vaccine_status"] == "Up to date"
            else "badge-amber" if row["vaccine_status"] == "Overdue"
            else "badge-gray"
        )
        with cols[idx % 3]:
            st.markdown(
                f"""
                <div class="pet-card">
                    <div class="pet-title">{row['name']} <span style="color:#94A3B8;font-size:0.85rem;">#{row['animal_id']}</span></div>
                    <div class="pet-meta">{row['breed_name']} · {row['sex']} · {row['life_stage']}</div>
                    <div>
                        <span class="badge badge-teal">{row['type_name']}</span>
                        <span class="badge {vac_class}">{row['vaccine_status']}</span>
                    </div>
                    <div style="margin-top:0.65rem;font-size:0.8rem;color:#64748B;">📍 {row['shelter']}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )


# =====================================================================
# PAGE 2: APPLICATIONS & ADOPTIONS (LIVE CRUD)
# =====================================================================
elif page == "Applications & Adoptions":
    st.markdown(
        """
        <div class="hero">
            <h1>Adoption Applications</h1>
            <p>Submit new adoption applications or review pending requests in real time.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    t1, t2 = st.tabs(["Review Pending Applications (UPDATE)", "Submit New Application (INSERT)"])

    with t1:
        with engine.connect() as conn:
            df_pending = pd.read_sql(
                text("""
                    SELECT app.application_id,
                           app.application_date,
                           a.animal_id,
                           COALESCE(a.name, 'Unnamed') AS animal_name,
                           CONCAT(ad.first_name, ' ', ad.last_name) AS adopter_name,
                           ad.email,
                           app.status
                    FROM adoption_applications app
                    JOIN animals a ON a.animal_id = app.animal_id
                    JOIN adopters ad ON ad.adopter_id = app.adopter_id
                    WHERE app.status = 'Pending'
                    ORDER BY app.application_date DESC
                    LIMIT 30
                """),
                conn,
            )

        st.dataframe(df_pending, use_container_width=True, hide_index=True)

        if not df_pending.empty:
            st.subheader("Quick Decision")
            c1, c2, c3 = st.columns([2, 1, 1])
            app_id = c1.selectbox("Select Application ID", df_pending["application_id"].tolist())
            if c2.button("Approve Application", type="primary", use_container_width=True):
                with engine.begin() as conn:
                    conn.execute(
                        text("UPDATE adoption_applications SET status = 'Approved' WHERE application_id = :id"),
                        {"id": int(app_id)},
                    )
                st.success(f"Application #{app_id} marked as Approved.")
                st.rerun()
            if c3.button("Reject Application", use_container_width=True):
                with engine.begin() as conn:
                    conn.execute(
                        text("UPDATE adoption_applications SET status = 'Rejected' WHERE application_id = :id"),
                        {"id": int(app_id)},
                    )
                st.warning(f"Application #{app_id} marked as Rejected.")
                st.rerun()

    with t2:
        with engine.connect() as conn:
            avail_df = pd.read_sql(
                text("SELECT animal_id, COALESCE(name, 'Unnamed') AS name FROM animals WHERE status LIKE '%Available%' ORDER BY animal_id"),
                conn,
            )
            adopters_df = pd.read_sql(
                text("SELECT adopter_id, CONCAT(first_name, ' ', last_name, ' (', email, ')') AS label FROM adopters ORDER BY adopter_id LIMIT 100"),
                conn,
            )

        with st.form("new_app_form"):
            animal_id = st.selectbox(
                "Available Animal",
                avail_df["animal_id"].tolist(),
                format_func=lambda x: f"#{x} — {avail_df.loc[avail_df['animal_id'] == x, 'name'].values[0]}",
            )
            adopter_id = st.selectbox(
                "Adopter",
                adopters_df["adopter_id"].tolist(),
                format_func=lambda x: adopters_df.loc[adopters_df["adopter_id"] == x, "label"].values[0],
            )
            submitted = st.form_submit_button("Submit Application", type="primary")
            if submitted:
                try:
                    with engine.begin() as conn:
                        conn.execute(
                            text("""
                                INSERT INTO adoption_applications (animal_id, adopter_id, application_date, status)
                                VALUES (:aid, :adid, :dt, 'Pending')
                            """),
                            {"aid": int(animal_id), "adid": int(adopter_id), "dt": date.today()},
                        )
                    st.success(f"Submitted new Pending application for Animal #{animal_id}!")
                    st.rerun()
                except Exception as e:
                    st.error(f"Error submitting application: {e}")


# =====================================================================
# PAGE 3: VET CLINIC & PHARMACY
# =====================================================================
elif page == "Vet Clinic & Pharmacy":
    st.markdown(
        """
        <div class="hero">
            <h1>Veterinary Clinic & Pharmacy</h1>
            <p>Monitor medication inventory alerts and schedule veterinary appointments.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    col_left, col_right = st.columns([1.2, 1])

    with col_left:
        st.subheader("Medication Inventory")
        with engine.connect() as conn:
            df_meds = pd.read_sql(
                text("""
                    SELECT m.medication_id, m.name, m.stock_qty, m.reorder_level, m.unit_price,
                           CASE WHEN m.stock_qty <= m.reorder_level THEN 'Reorder Needed' ELSE 'In Stock' END AS status
                    FROM medications m
                    ORDER BY (m.stock_qty <= m.reorder_level) DESC, m.stock_qty ASC
                """),
                conn,
            )
        st.dataframe(df_meds, use_container_width=True, hide_index=True)

    with col_right:
        st.subheader("Schedule Vet Appointment")
        with engine.connect() as conn:
            vets_df = pd.read_sql(
                text("SELECT vet_id, CONCAT('Dr. ', first_name, ' ', last_name, ' (', specialty, ')') AS label FROM veterinarians"),
                conn,
            )
            pets_df = pd.read_sql(
                text("SELECT animal_id, COALESCE(name, 'Unnamed') AS name FROM animals WHERE status LIKE '%Available%' LIMIT 50"),
                conn,
            )

        with st.form("vet_appt_form"):
            pet_id = st.selectbox(
                "Patient",
                pets_df["animal_id"].tolist(),
                format_func=lambda x: f"#{x} — {pets_df.loc[pets_df['animal_id'] == x, 'name'].values[0]}",
            )
            vet_id = st.selectbox(
                "Veterinarian",
                vets_df["vet_id"].tolist(),
                format_func=lambda x: vets_df.loc[vets_df["vet_id"] == x, "label"].values[0],
            )
            reason = st.selectbox("Reason", ["Annual Checkup", "Vaccination", "Injury", "Illness", "Follow-up"])
            appt_date = st.date_input("Date", value=date.today())
            book = st.form_submit_button("Book Appointment", type="primary")
            if book:
                with engine.begin() as conn:
                    conn.execute(
                        text("""
                            INSERT INTO appointments (animal_id, vet_id, appointment_datetime, reason, status)
                            VALUES (:aid, :vid, :dt, :rsn, 'Scheduled')
                        """),
                        {
                            "aid": int(pet_id),
                            "vid": int(vet_id),
                            "dt": datetime.combine(appt_date, datetime.now().time().replace(microsecond=0)),
                            "rsn": reason,
                        },
                    )
                st.success(f"Appointment scheduled for Animal #{pet_id}!")


# =====================================================================
# PAGE 4: SHELTER ANALYTICS
# =====================================================================
elif page == "Shelter Analytics":
    st.markdown(
        """
        <div class="hero">
            <h1>Shelter & Clinic Analytics</h1>
            <p>Live aggregations powered by your SQL views and analytical queries.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    c1, c2 = st.columns(2)

    with c1:
        st.subheader("Avg. Days in Shelter Before Adoption")
        with engine.connect() as conn:
            df_stays = pd.read_sql(
                text("""
                    SELECT t.type_name AS animal_type,
                           COUNT(*) AS adoptions,
                           ROUND(AVG(o.days_in_shelter), 1) AS avg_days
                    FROM outcomes o
                    JOIN intakes i ON o.intake_id = i.intake_id
                    JOIN animals a ON i.animal_id = a.animal_id
                    JOIN animal_types t ON t.type_id = a.type_id
                    WHERE o.outcome_group LIKE 'Adopted%'
                    GROUP BY t.type_name
                    HAVING COUNT(*) >= 20
                    ORDER BY avg_days DESC
                """),
                conn,
            )
        st.bar_chart(df_stays.set_index("animal_type")["avg_days"], color="#0F766E")

    with c2:
        st.subheader("Total Revenue by Clinic")
        with engine.connect() as conn:
            df_rev = pd.read_sql(
                text("""
                    SELECT c.name AS clinic, ROUND(SUM(p.amount), 2) AS total_revenue
                    FROM payments p
                    JOIN invoices i ON i.invoice_id = p.invoice_id
                    JOIN appointments a ON a.appointment_id = i.appointment_id
                    JOIN veterinarians v ON v.vet_id = a.vet_id
                    JOIN clinics c ON c.clinic_id = v.clinic_id
                    GROUP BY c.name
                    ORDER BY total_revenue DESC
                """),
                conn,
            )
        st.bar_chart(df_rev.set_index("clinic")["total_revenue"], color="#0F766E")