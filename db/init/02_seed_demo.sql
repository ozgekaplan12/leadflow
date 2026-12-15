-- A fictional seller and campaign for demos. Replace with your own.
INSERT INTO campaigns (name, seller_name, offer, icp_prompt, min_fit_score, daily_limit)
VALUES (
  'demo-food-producers',
  'Aqualine Process Systems (fictional)',
  'Industrial water treatment and wastewater recovery units for food and beverage plants. '
  'Typical outcome: lower water bills and easier compliance with discharge limits.',
  'Mid-sized food or beverage manufacturers (roughly 50-500 employees) that run their own '
  'production plant. Strong fit: dairy, juice, bottled water, meat processing, ready meals. '
  'Weak fit: restaurants, retailers, distributors without production, very small workshops. '
  'Best contacts: plant manager, operations director, technical manager, owner or general manager.',
  60,
  20
);
