
from flask import Flask, render_template, request, jsonify
import sqlite3
import os

app = Flask(__name__)

DATABASE = "database/smart_waiter.db"


# =====================================
# DATABASE CONNECTION
# =====================================

def get_database_connection():

    connection = sqlite3.connect(DATABASE)
    connection.row_factory = sqlite3.Row

    return connection


# =====================================
# CREATE DATABASE
# =====================================

def create_database():

    os.makedirs("database", exist_ok=True)

    connection = get_database_connection()
    cursor = connection.cursor()

    # CUSTOMER CHECKOUT TABLE
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS customer_orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            table_number INTEGER,
            status TEXT DEFAULT 'Pending',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # FOOD ORDERS TABLE
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            food_name TEXT NOT NULL,
            price REAL NOT NULL,
            quantity INTEGER NOT NULL,
            total REAL NOT NULL,
            status TEXT DEFAULT 'Pending',
            table_number INTEGER,
            order_group_id INTEGER
        )
    """)

    # ADD MISSING COLUMNS TO OLD DATABASE
    columns = [
        ("status", "TEXT DEFAULT 'Pending'"),
        ("table_number", "INTEGER"),
        ("order_group_id", "INTEGER")
    ]

    for column, definition in columns:

        try:
            cursor.execute(
                f"ALTER TABLE orders ADD COLUMN {column} {definition}"
            )

        except sqlite3.OperationalError:
            pass

    # RESTAURANT TABLES
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS restaurant_tables (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            table_number INTEGER UNIQUE NOT NULL,
            status TEXT DEFAULT 'Available'
        )
    """)

    # CREATE 10 TABLES
    for number in range(1, 11):

        cursor.execute("""
            INSERT OR IGNORE INTO restaurant_tables
            (table_number, status)
            VALUES (?, ?)
        """, (number, "Available"))

    connection.commit()
    connection.close()

    print("Database created successfully!")


# =====================================
# CUSTOMER HOME PAGE
# =====================================

@app.route("/")
def home():

    table_number = request.args.get("table", type=int)

    if table_number is not None:

        connection = get_database_connection()
        cursor = connection.cursor()

        cursor.execute("""
            SELECT table_number
            FROM restaurant_tables
            WHERE table_number = ?
        """, (table_number,))

        table = cursor.fetchone()

        connection.close()

        if table is None:
            return "Invalid table number!", 404

    return render_template(
        "index.html",
        table_number=table_number
    )


# =====================================
# CUSTOMER TABLE AVAILABILITY
# =====================================

@app.route("/table_availability")
def table_availability():

    connection = get_database_connection()
    cursor = connection.cursor()

    cursor.execute("""
        SELECT table_number, status
        FROM restaurant_tables
        ORDER BY table_number
    """)

    tables = cursor.fetchall()

    connection.close()

    return jsonify({
        "tables": [
            {
                "table_number": table["table_number"],
                "status": table["status"]
            }
            for table in tables
        ]
    })


# =====================================
# PLACE CUSTOMER ORDER
# =====================================

@app.route("/place_order", methods=["POST"])
def place_order():

    data = request.get_json()

    if not data or not isinstance(data.get("cart"), list) or not data["cart"]:
        return jsonify({
            "message": "Your cart is empty!"
        }), 400

    table_number = data.get("table_number")

    if table_number is not None:

        try:
            table_number = int(table_number)

        except (TypeError, ValueError):
            return jsonify({
                "message": "Invalid table number!"
            }), 400

    connection = get_database_connection()
    cursor = connection.cursor()

    try:

        # CHECK TABLE
        if table_number is not None:

            cursor.execute("""
                SELECT id
                FROM restaurant_tables
                WHERE table_number = ?
            """, (table_number,))

            if cursor.fetchone() is None:

                return jsonify({
                    "message": "Table not found!"
                }), 404

        # CREATE CUSTOMER CHECKOUT
        cursor.execute("""
            INSERT INTO customer_orders
            (table_number, status)
            VALUES (?, ?)
        """, (table_number, "Pending"))

        order_group_id = cursor.lastrowid

        # SAVE FOOD ITEMS
        for item in data["cart"]:

            name = item["name"]
            price = float(item["price"])
            quantity = int(item["quantity"])

            if not isinstance(name, str) or not name.strip():
                raise ValueError("Invalid food name")

            if price < 0 or quantity <= 0:
                raise ValueError("Invalid food details")

            total = price * quantity

            cursor.execute("""
                INSERT INTO orders (
                    food_name,
                    price,
                    quantity,
                    total,
                    status,
                    table_number,
                    order_group_id
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                name,
                price,
                quantity,
                total,
                "Pending",
                table_number,
                order_group_id
            ))

        # MARK TABLE OCCUPIED
        if table_number is not None:

            cursor.execute("""
                UPDATE restaurant_tables
                SET status = 'Occupied'
                WHERE table_number = ?
            """, (table_number,))

        connection.commit()

        return jsonify({
            "message": "Order saved successfully!",
            "order_id": order_group_id
        })

    except (KeyError, TypeError, ValueError):

        connection.rollback()

        return jsonify({
            "message": "Invalid order details!"
        }), 400

    except Exception as error:

        connection.rollback()

        print("Order error:", error)

        return jsonify({
            "message": "Could not save your order!"
        }), 500

    finally:
        connection.close()


# =====================================
# ADMIN DASHBOARD
# =====================================

@app.route("/admin")
def admin():

    connection = get_database_connection()
    cursor = connection.cursor()

    cursor.execute("""
        SELECT *
        FROM orders
        ORDER BY id DESC
    """)

    orders = cursor.fetchall()

    cursor.execute("""
        SELECT COALESCE(MAX(id), 0) AS latest_id
        FROM customer_orders
    """)

    latest_id = cursor.fetchone()["latest_id"]

    connection.close()

    return render_template(
        "admin.html",
        orders=orders,
        last_customer_order_id=latest_id
    )


# =====================================
# CHECK NEW CUSTOMER ORDERS
# =====================================

@app.route("/check_new_orders")
def check_new_orders():

    after_id = request.args.get("after_id", 0, type=int)

    connection = get_database_connection()
    cursor = connection.cursor()

    cursor.execute("""
        SELECT *
        FROM customer_orders
        WHERE id > ?
        ORDER BY id ASC
    """, (after_id,))

    new_orders = cursor.fetchall()

    result = []

    for order in new_orders:

        cursor.execute("""
            SELECT food_name, price, quantity, total
            FROM orders
            WHERE order_group_id = ?
            ORDER BY id ASC
        """, (order["id"],))

        items = cursor.fetchall()

        result.append({

            "order_id": order["id"],

            "table_number": order["table_number"],

            "items": [
                {
                    "name": item["food_name"],
                    "price": item["price"],
                    "quantity": item["quantity"],
                    "total": item["total"]
                }
                for item in items
            ],

            "total": sum(item["total"] for item in items)

        })

    connection.close()

    return jsonify({
        "orders": result
    })


# =====================================
# KITCHEN DASHBOARD
# =====================================

@app.route("/kitchen")
def kitchen():

    connection = get_database_connection()
    cursor = connection.cursor()

    cursor.execute("""
        SELECT *
        FROM orders
        WHERE status != 'Completed'
        ORDER BY id DESC
    """)

    orders = cursor.fetchall()

    cursor.execute("SELECT COALESCE(MAX(id), 0) AS latest_id FROM customer_orders")
    latest_order_id = cursor.fetchone()["latest_id"]

    connection.close()

    return render_template(
        "kitchen.html",
        orders=orders,
        latest_order_id=latest_order_id
    )


# =====================================
# UPDATE ORDER STATUS
# =====================================

@app.route("/update_status/<int:order_id>", methods=["POST"])
def update_status(order_id):

    data = request.get_json()

    status = data.get("status") if data else None

    allowed_statuses = [
        "Pending",
        "Preparing",
        "Ready",
        "Completed"
    ]

    if status not in allowed_statuses:

        return jsonify({
            "message": "Invalid order status!"
        }), 400

    connection = get_database_connection()
    cursor = connection.cursor()

    cursor.execute("""
        UPDATE orders
        SET status = ?
        WHERE id = ?
    """, (status, order_id))

    connection.commit()

    updated = cursor.rowcount

    connection.close()

    if updated == 0:

        return jsonify({
            "message": "Order not found!"
        }), 404

    return jsonify({
        "message": "Order status updated successfully!"
    })


# =====================================
# KITCHEN COMPLETES A WHOLE CUSTOMER ORDER
# =====================================

@app.route("/complete_customer_order/<int:order_group_id>", methods=["POST"])
def complete_customer_order(order_group_id):

    connection = get_database_connection()
    cursor = connection.cursor()

    cursor.execute("SELECT id FROM customer_orders WHERE id = ?", (order_group_id,))
    checkout = cursor.fetchone()

    if checkout is None:
        connection.close()
        return jsonify({"message": "Customer order not found!"}), 404

    cursor.execute("""
        SELECT COUNT(*) AS item_count
        FROM orders
        WHERE order_group_id = ?
    """, (order_group_id,))
    item_count = cursor.fetchone()["item_count"]

    if item_count == 0:
        connection.close()
        return jsonify({"message": "This order has no food items."}), 400

    cursor.execute("""
        UPDATE orders
        SET status = 'Completed'
        WHERE order_group_id = ?
    """, (order_group_id,))

    cursor.execute("""
        UPDATE customer_orders
        SET status = 'Ready'
        WHERE id = ?
    """, (order_group_id,))

    connection.commit()
    connection.close()

    return jsonify({"message": f"Order #{order_group_id} is ready. Admin has been notified."})


# =====================================
# ADMIN CHECKS ORDERS READY TO SERVE
# =====================================

@app.route("/ready_customer_orders")
def ready_customer_orders():

    connection = get_database_connection()
    cursor = connection.cursor()
    cursor.execute("""
        SELECT id, table_number, status
        FROM customer_orders
        WHERE status = 'Ready'
        ORDER BY id ASC
    """)
    rows = cursor.fetchall()
    result = []
    for row in rows:
        cursor.execute("""
            SELECT food_name, quantity, total
            FROM orders
            WHERE order_group_id = ?
            ORDER BY id ASC
        """, (row["id"],))
        items = cursor.fetchall()
        result.append({
            "order_id": row["id"],
            "table_number": row["table_number"],
            "items": [{"name": item["food_name"], "quantity": item["quantity"], "total": item["total"]} for item in items]
        })
    connection.close()
    return jsonify({"orders": result})


# =====================================
# ADMIN SERVES ORDER
# =====================================

@app.route("/serve_customer_order/<int:order_group_id>", methods=["POST"])
def serve_customer_order(order_group_id):

    connection = get_database_connection()
    cursor = connection.cursor()
    cursor.execute("SELECT table_number, status FROM customer_orders WHERE id = ?", (order_group_id,))
    checkout = cursor.fetchone()

    if checkout is None:
        connection.close()
        return jsonify({"message": "Customer order not found!"}), 404
    if checkout["status"] != "Ready":
        connection.close()
        return jsonify({"message": "This order is not ready to serve yet."}), 400

    cursor.execute("UPDATE customer_orders SET status = 'Served' WHERE id = ?", (order_group_id,))
    cursor.execute("UPDATE orders SET status = 'Served' WHERE order_group_id = ?", (order_group_id,))
    connection.commit()
    connection.close()
    return jsonify({"message": f"Order #{order_group_id} marked as served."})


# =====================================
# CUSTOMER CHECKS THEIR ORDER STATUS
# =====================================

@app.route("/customer_order_status/<int:order_group_id>")
def customer_order_status(order_group_id):

    connection = get_database_connection()
    cursor = connection.cursor()
    cursor.execute("SELECT status FROM customer_orders WHERE id = ?", (order_group_id,))
    row = cursor.fetchone()
    connection.close()
    if row is None:
        return jsonify({"message": "Order not found"}), 404
    return jsonify({"status": row["status"]})


# =====================================
# TABLE MANAGEMENT
# =====================================

@app.route("/tables")
def tables():

    connection = get_database_connection()
    cursor = connection.cursor()

    cursor.execute("""
        SELECT *
        FROM restaurant_tables
        ORDER BY table_number
    """)

    all_tables = cursor.fetchall()

    connection.close()

    return render_template(
        "tables.html",
        tables=all_tables
    )


# =====================================
# UPDATE TABLE STATUS
# =====================================

@app.route("/update_table_status/<int:table_id>", methods=["POST"])
def update_table_status(table_id):

    data = request.get_json()

    status = data.get("status") if data else None

    allowed_statuses = [
        "Available",
        "Occupied",
        "Reserved",
        "Cleaning"
    ]

    if status not in allowed_statuses:

        return jsonify({
            "message": "Invalid table status!"
        }), 400

    connection = get_database_connection()
    cursor = connection.cursor()

    cursor.execute("""
        UPDATE restaurant_tables
        SET status = ?
        WHERE id = ?
    """, (status, table_id))

    connection.commit()

    updated = cursor.rowcount

    connection.close()

    if updated == 0:

        return jsonify({
            "message": "Table not found!"
        }), 404

    return jsonify({
        "message": "Table status updated successfully!"
    })


# =====================================
# RUN APPLICATION
# =====================================

if __name__ == "__main__":

    create_database()

    app.run(
        host="0.0.0.0",
        port=5000,
        debug=True
    )
