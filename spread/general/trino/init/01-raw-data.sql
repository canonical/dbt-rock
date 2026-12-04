CREATE SCHEMA memory.raw;

CREATE TABLE memory.raw.customers (
    id INTEGER,
    first_name VARCHAR,
    last_name VARCHAR,
    email VARCHAR,
    created_at TIMESTAMP
);

INSERT INTO memory.raw.customers VALUES
    (1, 'Alice', 'Smith', 'Alice.Smith@Example.com', TIMESTAMP '2023-12-01 10:00:00'),
    (2, 'Bob', 'Jones', 'bob.jones@example.com', TIMESTAMP '2023-12-15 12:30:00'),
    (3, 'Carol', 'White', 'CAROL@EXAMPLE.COM', TIMESTAMP '2024-01-02 09:15:00'),
    (4, 'Dan', 'Brown', 'dan.brown@example.com', TIMESTAMP '2024-02-20 16:45:00');

CREATE TABLE memory.raw.orders (
    id INTEGER,
    customer_id INTEGER,
    order_date DATE,
    status VARCHAR,
    amount_cents INTEGER
);

INSERT INTO memory.raw.orders VALUES
    (1, 1, DATE '2024-01-05', 'completed', 1500),
    (2, 1, DATE '2024-02-10', 'completed', 2550),
    (3, 1, DATE '2024-03-01', 'returned', 999),
    (4, 2, DATE '2024-01-20', 'completed', 10000),
    (5, 2, DATE '2024-02-14', 'pending', 4200),
    (6, 3, DATE '2024-03-03', 'cancelled', 700);
