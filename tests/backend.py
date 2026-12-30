"""Run python tests/backend.py. No external database or credentials required."""
import os
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.update(DATABASE_URL="sqlite://", STARBUCKS_INIT_DB="1")

from sqlalchemy import event
from app import app, db, User, Order, Ticket, Review


class BackendTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.testing = True
        with app.app_context():
            for n in range(12):
                user = User(name=f"Test {n}", email=f"test{n}@example.com", password_hash="fixture")
                db.session.add(user)
                db.session.flush()
                db.session.add_all([
                    Order(user_id=user.id, product_name="test", price="123"),
                    Review(user_id=user.id, product_id=1, rating=5, content="test"),
                    Ticket(user_id=user.id, ticket_id=f"TKT-{n}", subject="test", message="test"),
                ])
            db.session.commit()

    def test_public_cache(self):
        client = app.test_client()
        self.assertEqual(client.get("/api/user").status_code, 401)
        guest = client.get("/home").data
        with client.session_transaction() as session:
            session["_user_id"] = "1"
        self.assertEqual(guest, client.get("/home").data)
        catalog = client.get("/api/catalog")
        self.assertIn("s-maxage=30", catalog.headers["Vercel-CDN-Cache-Control"])
        self.assertNotIn("specs", catalog.json[0])
        for path in ["/api/user", "/api/orders", "/api/tickets", "/api/products"]:
            result = client.get(path)
            self.assertEqual(result.status_code, 200)
            self.assertIn("no-store", result.headers["Cache-Control"])

    def test_query_limits(self):
        client = app.test_client()
        with client.session_transaction() as session:
            session["admin_authenticated"] = True
        with app.app_context():
            engine = db.engine
        queries = []
        def record(*args):
            queries.append(args[2])
        event.listen(engine, "before_cursor_execute", record)
        try:
            for path, limit in [("admin/orders", 1), ("admin/tickets", 2),
                                ("admin/counts", 1), ("product/1", 2)]:
                queries.clear()
                response = client.get("/api/" + path)
                self.assertEqual(response.status_code, 200)
                self.assertLessEqual(len(queries), limit, path)
                if path == "admin/counts":
                    self.assertEqual(response.json["order"], 12)
                else:
                    rows = response.json["reviews"] if path == "product/1" else response.json
                    self.assertEqual(len(rows), 12)
                    self.assertEqual(len({r["user_name"] for r in rows}), 12)
        finally:
            event.remove(engine, "before_cursor_execute", record)


if __name__ == "__main__":
    unittest.main()
