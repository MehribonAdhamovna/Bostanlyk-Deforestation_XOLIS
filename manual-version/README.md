# Bostanlyk Forest Loss Monitor

**Team name:** (fill in)
**Challenge:** Challenge 4: Deforestation Detection (Uzspace Hackathon 2026)

## 1. Team members and roles
| Name | Role |
|---|---|
| (name) | Satellite processing |
| (name) | Satellite processing / loss shapes |
| (name) | App developer |
| (name) | Validation |
| (name) | Documentation and presentation |

## 2. Project description and proposed solution
(Fill in: what problem we solve, area studied: Bostanlyk district, Charvak / Chimgan / Beldersay, years 2018 to 2025.)

## 3. Methodology and data sources
(Fill in: Sentinel-2 July-August composites, NDVI, thresholds used, loss rule, cause rules, Hansen GFC for comparison. Give exact dataset IDs and dates.)

## 4. Software dependencies and installation
```
pip install -r requirements.txt
```
Satellite processing notebooks need a free Google Earth Engine account. The app does not.

## 5. How to run the prototype and reproduce results
```
python make_dummy_data.py   # ONLY for testing with fake data
streamlit run app.py
```
(Fill in: which notebook produces outputs/loss_polygons.geojson, and in what order to run cells.)

## 6. Validation
(Fill in: number of sample points, 5-category table, Precision, Recall, F1, comparison with Hansen. These numbers describe only the checked sample.)

## 7. Limitations
(Fill in: shadows, sparse trees, presumed cause is a guess, Hansen is 30 m, imagery version used.)

## 8. Disclosure of AI-assisted components
See AI_LOG.md. (Fill in: which parts were AI-generated, and what the team ran, checked, and changed.)
