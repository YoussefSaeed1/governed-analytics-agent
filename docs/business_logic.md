# Business context (given to both agents)

The data describes a fictional manufacturer, Delta Consumer Products: 26 finished goods, 65 raw and
packaging materials, 249 BOM lines, 3 plants (P1, P2, P3), 9 production lines, 18 suppliers and 36 weekly
planning buckets from 2026-W42 to 2027-W24. All data is synthetic.

Today (the planning date) is **2026-10-14**, in week **2026-W42**. There is no history before that date:
every table is a forward plan.

Planning flow: demand → master production schedule (MPS) → bill of materials (BOM) explosion → material
requirements (MRP) → shortages → procurement recommendations → capacity check.

- Final demand = MAX(forecast, customer orders), per product and week. Units are cases.
- Planned production (MPS) = demand + safety stock − opening finished-goods inventory, rounded up to the batch size.
- Executable production = planned production reduced where material shortages block it.
  Plan attainment = executable ÷ planned.
- Gross requirement = planned production × BOM quantity × (1 + scrap).
- Net requirement = MAX(gross + safety stock − available inventory − scheduled receipts, 0), week by week.
- Order date = required delivery date − supplier lead time. A shortage is a net requirement whose order date
  has already passed, so a normal purchase order cannot arrive in time.
- Recommended purchase orders are sized to minimum order quantity multiples. Their week and month are the
  required delivery week and month. "Overdue" means the recommended order date has passed.
- Capacity hours = quantity ÷ run rate + batches × changeover time. Utilization = required ÷ available hours.
- Material quantities are in kg or pcs. Never add quantities of different materials; use value in EGP instead.
- Values are in EGP. Rates are ratios of sums, not averages of percentages.
