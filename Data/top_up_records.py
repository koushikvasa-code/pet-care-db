import random
from datetime import date, timedelta
from decimal import Decimal
from getpass import getpass

from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

random.seed(100)
password = getpass("Enter MySQL password: ")

db_url = URL.create(
    "mysql+mysqlconnector",
    username="root",
    password=password,
    host="localhost",
    database="pet_care_db",
)
engine = create_engine(db_url)

try:
    with engine.begin() as conn:
        # --------------------------------------------------------------
        # 1. TOP UP VACCINATIONS -> 1,000+
        # --------------------------------------------------------------
        cur_vac = conn.execute(text("SELECT COUNT(*) FROM vaccinations")).scalar_one()
        needed_vac = max(0, 1000 - cur_vac)

        if needed_vac > 0:
            animal_ids = conn.execute(
                text("SELECT animal_id FROM animals ORDER BY RAND() LIMIT :lim"),
                {"lim": needed_vac},
            ).scalars().all()
            vet_ids = conn.execute(text("SELECT vet_id FROM veterinarians")).scalars().all()

            vac_rows = []
            for aid in animal_ids:
                vac_date = date.today() - timedelta(days=random.randint(1, 365))
                vac_rows.append({
                    "animal_id": aid,
                    "vet_id": random.choice(vet_ids),
                    "vaccine_name": random.choice(["Rabies (1-year)", "DHPP", "Bordetella", "FVRCP"]),
                    "date_administered": vac_date,
                    "next_due_date": vac_date + timedelta(days=365),
                })

            conn.execute(
                text("""
                    INSERT INTO vaccinations (animal_id, vet_id, vaccine_name, date_administered, next_due_date)
                    VALUES (:animal_id, :vet_id, :vaccine_name, :date_administered, :next_due_date)
                """),
                vac_rows,
            )
            print(f"Inserted {len(vac_rows)} vaccinations (new total: {cur_vac + len(vac_rows)}).")

        # --------------------------------------------------------------
        # 2. TOP UP PRESCRIPTIONS -> 1,000+
        # --------------------------------------------------------------
        cur_rx = conn.execute(text("SELECT COUNT(*) FROM prescriptions")).scalar_one()
        needed_rx = max(0, 1000 - cur_rx)

        if needed_rx > 0:
            med_ids = conn.execute(text("SELECT medication_id FROM medications")).scalars().all()
            # Grab medical records that don't have a prescription yet
            unused_records = conn.execute(
                text("""
                    SELECT mr.record_id
                    FROM medical_records mr
                    LEFT JOIN prescriptions p ON p.record_id = mr.record_id
                    WHERE p.record_id IS NULL
                    LIMIT :lim
                """),
                {"lim": needed_rx},
            ).scalars().all()

            # If fewer than needed_rx are unused, pull extra records for a 2nd prescription
            if len(unused_records) < needed_rx:
                extra = conn.execute(
                    text("SELECT record_id FROM medical_records ORDER BY RAND() LIMIT :lim"),
                    {"lim": needed_rx - len(unused_records)},
                ).scalars().all()
                unused_records.extend(extra)

            rx_rows = [
                {
                    "record_id": rec_id,
                    "medication_id": random.choice(med_ids),
                    "quantity": random.randint(10, 30),
                    "dosage": random.choice(["1 tablet twice daily", "1 tablet daily", "5 ml twice daily"]),
                }
                for rec_id in unused_records
            ]

            conn.execute(
                text("""
                    INSERT INTO prescriptions (record_id, medication_id, quantity, dosage)
                    VALUES (:record_id, :medication_id, :quantity, :dosage)
                """),
                rx_rows,
            )
            print(f"Inserted {len(rx_rows)} prescriptions (new total: {cur_rx + len(rx_rows)}).")

        # --------------------------------------------------------------
        # 3. TOP UP ADOPTIONS -> 1,000+ (with matching Approved applications)
        # --------------------------------------------------------------
        cur_adopt = conn.execute(text("SELECT COUNT(*) FROM adoptions")).scalar_one()
        needed_adopt = max(0, 1000 - cur_adopt)

        if needed_adopt > 0:
            adopter_ids = conn.execute(text("SELECT adopter_id FROM adopters")).scalars().all()

            # Find historical adopted animals not already in adoptions or adoption_applications
            candidates = conn.execute(
                text("""
                    SELECT a.animal_id, i.intake_id, i.intake_date, o.outcome_date
                    FROM animals a
                    JOIN intakes i ON a.animal_id = i.animal_id
                    JOIN outcomes o ON i.intake_id = o.intake_id
                    WHERE o.outcome_group LIKE 'Adopted%'
                      AND o.outcome_date >= i.intake_date
                      AND i.intake_id NOT IN (SELECT intake_id FROM adoptions)
                      AND a.animal_id NOT IN (SELECT animal_id FROM adoption_applications)
                    GROUP BY a.animal_id, i.intake_id, i.intake_date, o.outcome_date
                    LIMIT :lim
                """),
                {"lim": needed_adopt * 2},
            ).mappings().all()

            seen_animals = set()
            inserted_adoptions = 0

            for row in candidates:
                if inserted_adoptions >= needed_adopt:
                    break
                if row["animal_id"] in seen_animals:
                    continue
                seen_animals.add(row["animal_id"])

                intake_d = row["intake_date"].date()
                outcome_d = row["outcome_date"].date()
                days_diff = max(0, (outcome_d - intake_d).days)
                app_date = intake_d + timedelta(days=random.randint(0, days_diff))

                res = conn.execute(
                    text("""
                        INSERT INTO adoption_applications (animal_id, adopter_id, application_date, status)
                        VALUES (:animal_id, :adopter_id, :app_date, 'Approved')
                    """),
                    {
                        "animal_id": row["animal_id"],
                        "adopter_id": random.choice(adopter_ids),
                        "app_date": app_date,
                    },
                )
                new_app_id = res.lastrowid

                conn.execute(
                    text("""
                        INSERT INTO adoptions (application_id, intake_id, adoption_date, adoption_fee)
                        VALUES (:app_id, :intake_id, :adopt_date, :fee)
                    """),
                    {
                        "app_id": new_app_id,
                        "intake_id": row["intake_id"],
                        "adopt_date": outcome_d,
                        "fee": Decimal(random.choice([25, 50, 75, 100, 125, 150, 175, 200])),
                    },
                )
                inserted_adoptions += 1

            print(f"Inserted {inserted_adoptions} adoptions + matching approved applications (new total: {cur_adopt + inserted_adoptions}).")

finally:
    engine.dispose()