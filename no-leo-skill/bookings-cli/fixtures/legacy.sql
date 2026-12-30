CREATE TABLE bookings (
  id INTEGER PRIMARY KEY,
  guest_name TEXT NOT NULL,
  room TEXT NOT NULL,
  stay_date TEXT NOT NULL,
  amount_cents INTEGER NOT NULL,
  status TEXT NOT NULL
);
INSERT INTO bookings VALUES
  (101, 'Mina', 'A1', '2027-01-10', 12500, 'confirmed'),
  (102, 'Ravi', 'B2', '2027-01-11', 9500, 'cancelled'),
  (103, 'Aya', 'A1', '2027-01-12', 11000, 'confirmed');
INSERT INTO bookings VALUES (104, 'Noor', 'C3', '2027-01-13', 14500, 'void');
