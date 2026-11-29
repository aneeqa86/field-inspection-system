# Data sources

**Everything in this project is demo data.**

| Data | Source | Licence / notes |
|---|---|---|
| Water network (pipes, valves, hydrants, pressure zones, work orders, inspections) | App 2, [Water Network Asset Risk Platform](https://github.com/aneeqa86/water-network-asset-risk-platform): a synthetic network generated along OpenStreetMap road centrelines in Al Malqa, Riyadh. Not a real utility network. | OSM-derived geometry © OpenStreetMap contributors, ODbL 1.0. See App 2's DATA-SOURCES.md. |
| Inspection submissions, defects, quick reports, sandbox work orders | Created by people using the forms in this project, or by tests | Demo data; the sandbox is purged regularly (`scripts/purge_sandbox.py`). |
| Inspection intervals, scoring rules, defect severity limits | Written for this project, illustrative only | Not an engineering standard. |
| Basemap | The ArcGIS Online org's default basemap (Esri) | Esri terms of use. |
| Arabic and Urdu text | Machine-drafted for this project | Under review; see [docs/I18N.md](docs/I18N.md). |

No personal data is collected beyond the signed-in user name of crew members (from ArcGIS) and an optional signature image. The public demo form records the inspector as "Demo visitor" and asks visitors not to enter personal information.
