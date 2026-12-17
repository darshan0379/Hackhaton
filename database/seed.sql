-- Sample Demonstration Data for Dunder Mifflin - Real-Time Shipment Tracker
-- Note: For admin login user creation with hashed passwords, prefer running `python backend/seed.py`.

USE dunder_supply_chain;

INSERT INTO shipments (
  tracking_id, customer_name, origin, destination, product_name, quantity, current_status, current_location, created_at, updated_at
) VALUES
  ('DM-2026-100001', 'Vance Refrigeration', 'Scranton, PA Warehouse', 'Scranton Business Park, Suite 210', '20lb Copy Paper (Cases)', 40, 'Delivered', 'Scranton Business Park, Suite 210', NOW() - INTERVAL 2 DAY, NOW() - INTERVAL 3 HOUR),
  ('DM-2026-100002', 'Lackawanna County School District', 'Scranton, PA Warehouse', 'Dunmore High School, PA', 'Recycled Printer Paper (Reams)', 250, 'Out for Delivery', 'Dunmore Local Depot, PA', NOW() - INTERVAL 1 DAY, NOW() - INTERVAL 45 MINUTE),
  ('DM-2026-100003', 'Harper & Associates Law Firm', 'Scranton, PA Warehouse', 'Philadelphia, PA', 'Premium Cardstock 110lb (Boxes)', 30, 'In Transit', 'Allentown Distribution Hub, PA', NOW() - INTERVAL 18 HOUR, NOW() - INTERVAL 2 HOUR),
  ('DM-2026-100004', 'Poor Richards Publishing', 'Scranton, PA Warehouse', 'New York, NY', 'Glossy Brochure Paper (Pallets)', 12, 'Delayed', 'I-80 East Weigh Station, NJ (Weather Hold)', NOW() - INTERVAL 2 DAY, NOW() - INTERVAL 1 HOUR),
  ('DM-2026-100005', 'Schrute Farms Bed & Breakfast', 'Scranton, PA Warehouse', 'Honesdale, PA', 'Heavyweight Parchment Stock (Packs)', 15, 'Picked Up', 'Scranton North Loading Dock', NOW() - INTERVAL 5 HOUR, NOW() - INTERVAL 30 MINUTE),
  ('DM-2026-100006', 'Utica Civic Hospital', 'Scranton, PA Warehouse', 'Utica, NY', 'Medical Thermal Rolls & Legal Pads', 85, 'Created', 'Scranton, PA Warehouse', NOW() - INTERVAL 1 HOUR, NOW() - INTERVAL 1 HOUR)
ON DUPLICATE KEY UPDATE tracking_id = tracking_id;

-- Historical updates for DM-2026-100001 (Delivered)
INSERT INTO shipment_updates (shipment_id, status, location, notes, updated_at)
SELECT id, 'Created', 'Scranton, PA Warehouse', 'Order verified by warehouse team (Darryl Philbin).', NOW() - INTERVAL 2 DAY
FROM shipments WHERE tracking_id = 'DM-2026-100001'
  AND NOT EXISTS (SELECT 1 FROM shipment_updates u WHERE u.shipment_id = shipments.id AND u.status = 'Created');

INSERT INTO shipment_updates (shipment_id, status, location, notes, updated_at)
SELECT id, 'Picked Up', 'Scranton, PA Warehouse', 'Loaded onto Delivery Van #4.', NOW() - INTERVAL 1 DAY
FROM shipments WHERE tracking_id = 'DM-2026-100001'
  AND NOT EXISTS (SELECT 1 FROM shipment_updates u WHERE u.shipment_id = shipments.id AND u.status = 'Picked Up');

INSERT INTO shipment_updates (shipment_id, status, location, notes, updated_at)
SELECT id, 'Out for Delivery', 'Scranton Business Park, PA', 'Driver arriving at Suite 210.', NOW() - INTERVAL 5 HOUR
FROM shipments WHERE tracking_id = 'DM-2026-100001'
  AND NOT EXISTS (SELECT 1 FROM shipment_updates u WHERE u.shipment_id = shipments.id AND u.status = 'Out for Delivery');

INSERT INTO shipment_updates (shipment_id, status, location, notes, updated_at)
SELECT id, 'Delivered', 'Scranton Business Park, Suite 210', 'Signed by Bob Vance.', NOW() - INTERVAL 3 HOUR
FROM shipments WHERE tracking_id = 'DM-2026-100001'
  AND NOT EXISTS (SELECT 1 FROM shipment_updates u WHERE u.shipment_id = shipments.id AND u.status = 'Delivered');

-- Historical updates for DM-2026-100003 (In Transit)
INSERT INTO shipment_updates (shipment_id, status, location, notes, updated_at)
SELECT id, 'Created', 'Scranton, PA Warehouse', 'Order queued for regional dispatch.', NOW() - INTERVAL 18 HOUR
FROM shipments WHERE tracking_id = 'DM-2026-100003'
  AND NOT EXISTS (SELECT 1 FROM shipment_updates u WHERE u.shipment_id = shipments.id AND u.status = 'Created');

INSERT INTO shipment_updates (shipment_id, status, location, notes, updated_at)
SELECT id, 'Picked Up', 'Scranton Freight Terminal', 'Scanned onto I-476 South carrier.', NOW() - INTERVAL 12 HOUR
FROM shipments WHERE tracking_id = 'DM-2026-100003'
  AND NOT EXISTS (SELECT 1 FROM shipment_updates u WHERE u.shipment_id = shipments.id AND u.status = 'Picked Up');

INSERT INTO shipment_updates (shipment_id, status, location, notes, updated_at)
SELECT id, 'In Transit', 'Allentown Distribution Hub, PA', 'Cleared regional sorting facility.', NOW() - INTERVAL 2 HOUR
FROM shipments WHERE tracking_id = 'DM-2026-100003'
  AND NOT EXISTS (SELECT 1 FROM shipment_updates u WHERE u.shipment_id = shipments.id AND u.status = 'In Transit');

-- Historical updates for DM-2026-100004 (Delayed)
INSERT INTO shipment_updates (shipment_id, status, location, notes, updated_at)
SELECT id, 'Created', 'Scranton, PA Warehouse', 'Palletized for NYC delivery.', NOW() - INTERVAL 2 DAY
FROM shipments WHERE tracking_id = 'DM-2026-100004'
  AND NOT EXISTS (SELECT 1 FROM shipment_updates u WHERE u.shipment_id = shipments.id AND u.status = 'Created');

INSERT INTO shipment_updates (shipment_id, status, location, notes, updated_at)
SELECT id, 'In Transit', 'Stroudsburg, PA', 'Crossing Delaware Water Gap.', NOW() - INTERVAL 16 HOUR
FROM shipments WHERE tracking_id = 'DM-2026-100004'
  AND NOT EXISTS (SELECT 1 FROM shipment_updates u WHERE u.shipment_id = shipments.id AND u.status = 'In Transit');

INSERT INTO shipment_updates (shipment_id, status, location, notes, updated_at)
SELECT id, 'Delayed', 'I-80 East Weigh Station, NJ (Weather Hold)', 'Heavy sleet delaying highway transit by ~4 hours.', NOW() - INTERVAL 1 HOUR
FROM shipments WHERE tracking_id = 'DM-2026-100004'
  AND NOT EXISTS (SELECT 1 FROM shipment_updates u WHERE u.shipment_id = shipments.id AND u.status = 'Delayed');
