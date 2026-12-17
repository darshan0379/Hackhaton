-- Sample Demonstration Data for Dunder Mifflin - Live GPS Shipment Tracker
-- Recommended: Run `python backend/seed.py` so users, drivers, hashed passwords, and GPS trails are created automatically.

USE dunder_supply_chain;

INSERT INTO shipments (
  tracking_id, access_code, customer_name,
  origin, origin_lat, origin_lng,
  destination, dest_lat, dest_lng,
  product_name, quantity, current_status, current_location,
  latest_lat, latest_lng, latest_accuracy, latest_speed, latest_gps_at,
  eta_status, created_at, updated_at
) VALUES
  ('DM-2026-100001', '1001', 'Vance Refrigeration', 'Scranton, PA Warehouse', 41.408969, -75.662412, 'Scranton Business Park, Suite 210', 41.416500, -75.641200, '20lb Copy Paper (Cases)', 40, 'Delivered', 'Scranton Business Park, Suite 210', 41.416500, -75.641200, 8.0, 0.0, NOW() - INTERVAL 3 HOUR, 'arrived', NOW() - INTERVAL 2 DAY, NOW() - INTERVAL 3 HOUR),
  ('DM-2026-100003', '1003', 'Harper & Associates Law Firm', 'Scranton, PA Warehouse', 41.408969, -75.662412, 'Philadelphia, PA', 39.952583, -75.165222, 'Premium Cardstock 110lb (Boxes)', 30, 'In Transit', 'Allentown Distribution Hub, PA', 40.608430, -75.490183, 12.0, 24.5, NOW() - INTERVAL 2 HOUR, 'stale', NOW() - INTERVAL 18 HOUR, NOW() - INTERVAL 2 HOUR),
  ('DM-2026-100004', '1004', 'Poor Richards Publishing', 'Scranton, PA Warehouse', 41.408969, -75.662412, 'New York, NY', 40.712776, -74.005974, 'Glossy Brochure Paper (Pallets)', 12, 'Delayed', 'I-80 East Weigh Station, NJ (Weather Hold)', 40.916500, -74.985200, 19.0, 0.0, NOW() - INTERVAL 1 HOUR, 'stale', NOW() - INTERVAL 2 DAY, NOW() - INTERVAL 1 HOUR)
ON DUPLICATE KEY UPDATE tracking_id = tracking_id;
