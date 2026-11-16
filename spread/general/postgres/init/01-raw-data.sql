-- Source data loaded by the postgres container on first start
-- (mounted into /docker-entrypoint-initdb.d).

CREATE SCHEMA raw;

CREATE TABLE raw.customers (
    id         integer PRIMARY KEY,
    first_name text        NOT NULL,
    last_name  text        NOT NULL,
    email      text        NOT NULL,
    created_at timestamptz NOT NULL
);

CREATE TABLE raw.orders (
    id           integer PRIMARY KEY,
    customer_id  integer NOT NULL REFERENCES raw.customers (id),
    order_date   date    NOT NULL,
    status       text    NOT NULL,
    amount_cents integer NOT NULL
);

INSERT INTO raw.customers (id, first_name, last_name, email, created_at) VALUES
    (1, 'Alice', 'Smith', 'Alice.Smith@Example.com', '2023-12-01 10:00:00+00'),
    (2, 'Bob',   'Jones', 'bob.jones@example.com',   '2023-12-15 12:30:00+00'),
    (3, 'Carol', 'White', 'CAROL@EXAMPLE.COM',       '2024-01-02 09:15:00+00'),
    (4, 'Dan',   'Brown', 'dan.brown@example.com',   '2024-02-20 16:45:00+00');

INSERT INTO raw.orders (id, customer_id, order_date, status, amount_cents) VALUES
    (1, 1, '2024-01-05', 'completed',  1500),
    (2, 1, '2024-02-10', 'completed',  2550),
    (3, 1, '2024-03-01', 'returned',    999),
    (4, 2, '2024-01-20', 'completed', 10000),
    (5, 2, '2024-02-14', 'pending',    4200),
    (6, 3, '2024-03-03', 'cancelled',   700);
