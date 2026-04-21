# MA Gateway Checkbook Inventory

Last verified: 2026-04-18

## Tier 1: City-Level Checkbook Dataset Available

| City | Platform | Portal | Dataset Endpoint | Notes |
| --- | --- | --- | --- | --- |
| Brockton | ClearGov | `https://brockton.ma.us/city-departments/auditing/` | `https://www.cleargov.com/massachusetts/plymouth/city/brockton` | City auditing page links to Open Checkbook |
| Chelsea | Socrata Open Finance | `https://chelseama.finance.socrata.com/` | same host (`/resource/{id}.json`) | Checkbook + payroll dashboards on Socrata |
| Chicopee | OpenCheck.net | `https://chicopee.opencheck.net/` | OpenCheck export endpoint | CSV/TAB/XLSX export available |
| Leominster | OpenCheck.net | `http://leominster.opencheck.net/` | OpenCheck export endpoint | CSV/TAB/XLSX export available |
| Lowell | ClearGov | `https://www.lowellma.gov/` | `https://www.cleargov.com/massachusetts/middlesex/city/lowell` | ClearGov embed/reference on city page |
| Malden | ClearGov | `https://www.cityofmalden.org/306/Transparency` | `https://cleargov.com/massachusetts/middlesex/city/malden` | Transparency page links to ClearGov |
| Methuen | Socrata Open Finance | `https://cityofmethuen-ma-of.finance.socrata.com/` | same host (`/resource/{id}.json`) | City transparency dashboard |
| New Bedford | Custom OpenCheckbook | `https://www.newbedford-ma.gov/auditors-office/opencheckbook/` | TBD after fingerprinting | Official auditor OpenCheckbook page |
| Revere | Archival Data.gov | `https://catalog.data.gov/dataset/open-checkbook-fy2021-dataset-02dd0` | Data.gov dataset | Historical only, not current-year portal |
| Springfield | HTML checkbook pages | `https://www.springfield-ma.gov/finance/checkbook` | `https://www.springfield-ma.gov/finance/checkbook-payroll` | OTPS + payroll checkbook pages |
| Worcester | ArcGIS Hub | `https://opendata.worcesterma.gov/search?q=open%20checkbook` | `https://opendata.worcesterma.gov/datasets/open-checkbook-fy26/about` | Per-fiscal-year open checkbook datasets |

## Tier 2: No City-Level Checkbook Found (Use CTHRU Fallback)

Use `https://cthruspending.mass.gov/` with `vendor=CITY OF <CITYNAME>`.

Attleboro, Barnstable, Everett, Fall River, Fitchburg, Haverhill, Holyoke, Lawrence, Lynn, Peabody, Pittsfield, Quincy, Salem, Taunton, Westfield.

### Notes on scope

- CTHRU is `state -> city` payments, not `city -> vendor` disbursements.
- Fall River and Peabody have OpenGov portals for procurement/services, not open checkbook datasets.
- Barnstable County has a county Open Finance portal; this inventory is for Gateway **cities**.
