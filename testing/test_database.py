from getpass import getpass
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL
from sqlalchemy.exc import IntegrityError

password = getpass("Enter MySQL password: ")

db_url = URL.create(
    "mysql+mysqlconnector",
    username="root",
    password=password,
    host="localhost",
    database="pet_care_db",
)
engine = create_engine(db_url)

results = []


def record(test_id, name, passed, details):
    status = "PASS" if passed else "FAIL"
    results.append((test_id, name, status, details))
    print(f"[{status}] {test_id}: {name} -> {details}")


print("\n=== Running pet_care_db Test Suite ===\n")

try:
    # ------------------------------------------------------------------
    # TC-01: CRUD - CREATE & READ (Adopter)
    # ------------------------------------------------------------------
    with engine.begin() as conn:
        res = conn.execute(
            text("""
                INSERT INTO adopters (first_name, last_name, phone, address, email)
                VALUES ('Test', 'Adopter', '555-0100', '123 Test Ln', 'test.adopter.qa@example.com')
            """)
        )
        test_adopter_id = res.lastrowid
        row = conn.execute(
            text("SELECT first_name, email FROM adopters WHERE adopter_id = :id"),
            {"id": test_adopter_id},
        ).mappings().first()

    passed = row is not None and row["email"] == "test.adopter.qa@example.com"
    record("TC-01", "CRUD Create & Read (adopters)", passed, f"Inserted & read adopter_id={test_adopter_id}")

    # ------------------------------------------------------------------
    # TC-02: CRUD - UPDATE (Adopter)
    # ------------------------------------------------------------------
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE adopters SET phone = '555-9999' WHERE adopter_id = :id"),
            {"id": test_adopter_id},
        )
        updated_phone = conn.execute(
            text("SELECT phone FROM adopters WHERE adopter_id = :id"),
            {"id": test_adopter_id},
        ).scalar_one()

    record("TC-02", "CRUD Update (adopters)", updated_phone == "555-9999", f"Updated phone='{updated_phone}'")

    # ------------------------------------------------------------------
    # TC-03: CRUD - DELETE (Adopter)
    # ------------------------------------------------------------------
    with engine.begin() as conn:
        conn.execute(
            text("DELETE FROM adopters WHERE adopter_id = :id"),
            {"id": test_adopter_id},
        )
        remaining = conn.execute(
            text("SELECT COUNT(*) FROM adopters WHERE adopter_id = :id"),
            {"id": test_adopter_id},
        ).scalar_one()

    record("TC-03", "CRUD Delete (adopters)", remaining == 0, f"Remaining rows for id={test_adopter_id}: {remaining}")

    # ------------------------------------------------------------------
    # TC-04: Constraint - Foreign Key Rejection (Invalid animal_id)
    # ------------------------------------------------------------------
    fk_blocked = False
    try:
        with engine.begin() as conn:
            conn.execute(
                text("""
                    INSERT INTO appointments (animal_id, vet_id, appointment_datetime, reason, status)
                    VALUES (-99999, 1, '2026-11-20 10:00:00', 'FK Test', 'Scheduled')
                """)
            )
    except IntegrityError:
        fk_blocked = True

    record("TC-04", "FK Constraint Rejection (appointments)", fk_blocked, "Rejected non-existent animal_id=-99999")

    # ------------------------------------------------------------------
    # TC-05: Complex Query - Multi-table JOIN & Aggregation
    # ------------------------------------------------------------------
    with engine.connect() as conn:
        rows = conn.execute(
            text("""
                SELECT t.type_name, COUNT(*) AS total_animals
                FROM animals a
                JOIN animal_types t ON t.type_id = a.type_id
                GROUP BY t.type_name
                ORDER BY total_animals DESC
                LIMIT 3
            """)
        ).mappings().all()

    passed = len(rows) > 0 and rows[0]["total_animals"] > 0
    summary = ", ".join(f"{r['type_name']}: {r['total_animals']}" for r in rows)
    record("TC-05", "Complex Query (JOIN + GROUP BY)", passed, f"Top types -> {summary}")

    # ------------------------------------------------------------------
    # TC-06: Complex Query - Window Function (Clinic Running Revenue)
    # ------------------------------------------------------------------
    with engine.connect() as conn:
        rows = conn.execute(
            text("""
                WITH monthly AS (
                    SELECT c.clinic_id, c.name AS clinic,
                           DATE_FORMAT(p.payment_date, '%Y-%m') AS month,
                           SUM(p.amount) AS revenue
                    FROM payments p
                    JOIN invoices i      ON i.invoice_id = p.invoice_id
                    JOIN appointments a  ON a.appointment_id = i.appointment_id
                    JOIN veterinarians v ON v.vet_id = a.vet_id
                    JOIN clinics c       ON c.clinic_id = v.clinic_id
                    GROUP BY c.clinic_id, c.name, month
                )
                SELECT clinic, month, ROUND(revenue, 2) AS revenue,
                       ROUND(SUM(revenue) OVER (PARTITION BY clinic_id ORDER BY month), 2) AS running_total
                FROM monthly
                LIMIT 5
            """)
        ).mappings().all()

    passed = len(rows) > 0 and all(r["running_total"] >= r["revenue"] for r in rows)
    record("TC-06", "Complex Query (5-table JOIN + Window)", passed, f"Returned {len(rows)} rows; running_total >= revenue verified")

    # ------------------------------------------------------------------
    # TC-07: Transaction - Atomic COMMIT (Medication Stock Update)
    # ------------------------------------------------------------------
    with engine.connect() as conn:
        med = conn.execute(
            text("SELECT medication_id, stock_qty FROM medications LIMIT 1")
        ).mappings().first()
        med_id, orig_qty = med["medication_id"], med["stock_qty"]

    with engine.begin() as conn:
        conn.execute(
            text("UPDATE medications SET stock_qty = stock_qty - 1 WHERE medication_id = :id"),
            {"id": med_id},
        )

    with engine.connect() as conn:
        new_qty = conn.execute(
            text("SELECT stock_qty FROM medications WHERE medication_id = :id"),
            {"id": med_id},
        ).scalar_one()

    # Restore original stock_qty
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE medications SET stock_qty = :qty WHERE medication_id = :id"),
            {"qty": orig_qty, "id": med_id},
        )

    record("TC-07", "Transaction COMMIT (medications)", new_qty == orig_qty - 1, f"stock_qty {orig_qty} -> {new_qty} (restored to {orig_qty})")

    # ------------------------------------------------------------------
    # TC-08: Transaction - ROLLBACK on Error
    # ------------------------------------------------------------------
    rolled_back = False
    try:
        with engine.begin() as conn:
            conn.execute(
                text("UPDATE medications SET stock_qty = 99999 WHERE medication_id = :id"),
                {"id": med_id},
            )
            # Trigger an intentional FK error inside the same transaction
            conn.execute(
                text("""
                    INSERT INTO adoption_applications (animal_id, adopter_id, application_date, status)
                    VALUES (-99999, -99999, '2026-11-20', 'Pending')
                """)
            )
    except IntegrityError:
        rolled_back = True

    with engine.connect() as conn:
        after_rollback_qty = conn.execute(
            text("SELECT stock_qty FROM medications WHERE medication_id = :id"),
            {"id": med_id},
        ).scalar_one()

    passed = rolled_back and after_rollback_qty == orig_qty
    record("TC-08", "Transaction ROLLBACK on Error", passed, f"Error caught; stock_qty remained {after_rollback_qty}")

finally:
    engine.dispose()

total = len(results)
passed_count = sum(1 for r in results if r[2] == "PASS")
print(f"\n=== Summary: {passed_count}/{total} tests passed ===\n")