
# DeepCanopy Observatory

**A living environmental research and monitoring platform for the central Brazilian Amazon.**

[![Publish Observatory](https://github.com/geologyin5/deep-canopy-observatory/actions/workflows/publish-observatory.yml/badge.svg)](https://github.com/geologyin5/deep-canopy-observatory/actions/workflows/publish-observatory.yml)
[![Website](https://img.shields.io/badge/Explore-DeepCanopy%20Observatory-175747)](https://observatory.deepcanopystudio.com/)
[![Sponsor](https://img.shields.io/badge/Support-Open%20Science-175747)](https://observatory.deepcanopystudio.com/support.html)

[Visit the Observatory](https://observatory.deepcanopystudio.com/) | [Data Catalogue](https://observatory.deepcanopystudio.com/downloads.html) | [Scientific Methods](https://observatory.deepcanopystudio.com/methods.html) | [Research Bulletins](https://observatory.deepcanopystudio.com/reports.html)

## About the Project

DeepCanopy Observatory is an independently developed environmental science initiative founded by Sarah Delgado. It integrates satellite remote sensing, environmental reanalysis, hydrological observations, geospatial analysis and automated data processing into a publicly accessible research platform.

The initial geographic focus is the central Brazilian Amazon near Manaus, including the lower Rio Negro and portions of the Solimões River basin. The project builds on independent research into forest condition, disturbance and proportional resistance, alongside field expeditions and science communication through DeepCanopy Studio.

The goal is to develop a sustained environmental record that researchers, students, educators and the public can explore, download and critically evaluate.

DeepCanopy Observatory is a living research infrastructure project rather than a static dataset or an official environmental warning service.

## A Continuously Developing Environmental Archive

The observatory is designed to grow in two directions simultaneously: collecting newly available observations and progressively extending its historical records.

Scheduled GitHub Actions workflows retrieve and process upstream data, apply dataset-specific quality checks, archive results and preserve processing progress across runs where applicable.

```mermaid
flowchart TD
    A[Environmental Data Providers] --> B[Automated Collection]
    B --> C[Quality Screening and Processing]
    C --> D[New Environmental Observations]
    C --> E[Historical Data Backfill]
    D --> F[Growing Environmental Archive]
    E --> F
    F --> G[Scientific Analysis]
    F --> H[Data Catalogue and GIS Downloads]
    G --> I[Automated Website Publication]
    H --> I
    I --> J[DeepCanopy Observatory]
```

### Ongoing Environmental Monitoring

New environmental observations are collected as upstream products become available. Individual datasets operate at different temporal resolutions and publication intervals.

### Historical Data Backfilling

Historical records are progressively retrieved and processed in manageable batches. This allows the observatory to operate while its historical archive continues to expand.

Historical coverage will increase over time as scheduled workflows successfully retrieve and process additional observations.

### Resumable Spatial Processing

The regional Condition–Disturbance Resistance reconstruction divides the study region into 624 spatial processing tiles.

Completed calculations are retained, allowing subsequent processing runs to continue working through unfinished areas without rebuilding the entire archive.

Scheduled processing is subject to configuration, data availability and computational quotas.

### Automated Website Publication

Successful collection workflows can trigger automated publication of the observatory, including:

- Updated environmental archives.
- Interactive maps and scientific visualizations.
- Derived environmental indicators.
- Historical and contemporary CDR results.
- Scientific monitoring bulletins.
- Dataset catalogues and download links.
- Data coverage and processing statistics.

The platform becomes more comprehensive over time without requiring manual website updates for every new observation.

### Data Availability

Archive dates, spatial coverage, observation availability and processing status are documented throughout the platform.

Missing observations are not treated as zero, and partially processed datasets are not presented as complete regional results.

Data are not necessarily real-time. Scheduled processing may be delayed or interrupted, and historical records may be revised as additional observations become available.

## Environmental Datasets

| Dataset | Primary Source | Temporal Resolution |
|---|---|---|
| Rainfall | ECMWF ERA5 via Open-Meteo | Daily |
| Air Temperature | ECMWF ERA5 via Open-Meteo | Daily |
| Soil Moisture | ECMWF ERA5 via Open-Meteo | Daily, three soil depths |
| Drought and SPI | Derived ERA5 precipitation | Monthly |
| River Stage | ANA HidroWeb / ServiceANA | Daily and recent telemetry |
| Thermal Anomalies | NASA FIRMS / VIIRS | Recent and historical detections |
| Vegetation Condition | MODIS MOD13Q1 v061 | 16-day composites |
| Landsat Spectral Indices | USGS Landsat Collection 2 Level-2 | Annual |
| Historical CDR | Landsat and JRC Global Surface Water | 1990–2024 reconstruction |
| Contemporary CDR | Landsat with historical reference condition | Quarterly and annual from 2025 |

Regional environmental summaries use a shared 80-cell, 0.25-degree geographic grid. CDR raster reconstruction is calculated separately at a spatial resolution of 30 metres.

The temporal ranges describe the intended archive structure and do not guarantee that every observation has already been collected.

## Condition–Disturbance Resistance (CDR)

A central scientific component of DeepCanopy Observatory is the Condition–Disturbance Resistance framework developed by Sarah Delgado.

The framework separates absolute spectral condition, bounded directional disturbance and proportional retention of historical reference condition.

### Mathematical Specification

Canopy condition:

$$
C_t = 0.6 NDVI_t + 0.4 NBR_t
$$

Historical reference condition:

$$
C_0 = \frac{1}{n_H}\sum_{t \in H} C_t
$$

Bounded disturbance:

$$
D_t = \min(C_0,\max(0,C_0-C_t))
$$

Proportional resistance:

$$
R_t = \frac{C_0-D_t}{C_0}, \quad C_0 > 0
$$

The historical reference period is 1990–2013, with the original contemporary evaluation period extending from 2014–2024.

Resistance values are bounded between zero and one for eligible observations.

- R = 1 indicates that historical spectral reference condition has been met or exceeded.
- R between 0 and 1 indicates partial retention of reference condition.
- R = 0 indicates saturation of the bounded spectral deficit.

CDR provides a remotely sensed measure of proportional spectral condition retention rather than a direct measurement of ecosystem health, biodiversity or ecological resilience.

### Original Research and Automated Reconstruction

The original research and automated reconstruction are intentionally distinguished.

The original analysis used August Landsat imagery, 33 usable annual observations and Landsat QA-based historical water screening.

The experimental automated reconstruction uses annual composites, all 35 candidate calendar years, JRC surface-water screening and a rectangular processing footprint.

The automated reconstruction is therefore not an exact replication of the original research.

Independent ecological validation and documented disturbance exposure remain necessary for interpreting CDR as ecological resistance to specific disturbances.

[Explore the CDR Framework](https://observatory.deepcanopystudio.com/cdr.html)

## Scientific Research Tools

DeepCanopy Observatory provides interactive research and analytical tools, including:

- Environmental time-series exploration.
- Geographic and spatial visualization.
- Historical environmental comparisons.
- Precipitation anomalies and drought indices.
- Pearson and Spearman correlation.
- Lagged environmental relationships.
- Linear regression.
- Multivariable regression.
- Mann–Kendall trend analysis.
- Sen's slope estimation.
- Spatial autocorrelation.
- Global and local Moran's I.
- CDR methodological sensitivity analysis.
- Contemporary CDR monitoring.
- CDR–environment relationships.
- Automated monthly scientific monitoring bulletins.

Statistical analyses are exploratory and do not independently establish causation.

## Data Access and Downloads

The centralized data catalogue allows researchers to locate and download currently available environmental datasets by collection, period and file format.

Available formats include:

- CSV
- XLSX
- JSON
- GeoJSON
- GeoTIFF

Datasets can be used in research workflows involving ArcGIS Pro, QGIS, Python, R and other scientific analysis environments, subject to applicable data-use conditions.

GIS-ready CDR raster products are maintained through versioned GitHub Releases as processing and archiving are completed.

[Explore the Data Catalogue](https://observatory.deepcanopystudio.com/downloads.html)

[Explore Raster Releases](https://github.com/geologyin5/deep-canopy-observatory/releases)

## Scientific Transparency and Reproducibility

DeepCanopy Observatory aims to promote transparent and reproducible environmental research through:

- Documented mathematical formulations.
- Explicit data provenance.
- Scientific references and citations.
- Dataset-specific quality screening.
- Observation and spatial coverage reporting.
- Source revision tracking.
- Versioned CDR method identifiers.
- Methodological sensitivity analysis.
- Publicly accessible processing scripts.
- Documented scientific limitations.

Researchers using observatory data should retain the downloaded files, access date, source revision, observation period, coverage information and applicable methodological identifiers.

Monthly scientific bulletins are rolling retrospective summaries and may change as historical archives expand.

Public accessibility does not itself grant unrestricted reuse rights. Upstream datasets remain subject to their respective licensing and attribution requirements. A repository-wide software license and separate data licensing policy have not yet been established.

[Scientific Documentation and Citations](https://observatory.deepcanopystudio.com/methods.html)

## Technical Architecture

The observatory is developed using:

- Python
- Google Earth Engine
- JavaScript
- HTML and CSS
- GitHub Actions
- GitHub Pages
- Satellite remote sensing
- Geospatial data processing
- Automated scientific workflows

### Repository Structure

| Location | Purpose |
|---|---|
| `.github/workflows/` | Automated collection, historical backfilling, processing and publication |
| `.github/scripts/` | Scientific calculations, data processing and website generation |
| `data/` | Environmental archives and processing metadata |
| Root HTML files | Interactive scientific explorers and documentation |
| GitHub Releases | Versioned raster products |

Automated collection depends on upstream provider availability, configured credentials, computing quotas and successful workflow execution.

## Citation

### DeepCanopy Observatory

Delgado, S. L. (n.d.). *DeepCanopy Observatory* [Living research website]. DeepCanopy Studio. https://observatory.deepcanopystudio.com/

Please include your access date and source revision when citing downloaded datasets.

### Original CDR Research

Delgado, S. L. (2026). *Operationalizing Ecological Resistance from Remote Sensing: A Condition–Disturbance Framework* [Research poster]. ESS Open Archive.

DOI: https://doi.org/10.22541/essoar.15013773/v1

The original CDR research should be cited for its reported scientific findings. Observatory datasets and experimental reconstruction outputs should be cited separately.

The scientific documentation page provides additional references, data-provider acknowledgements and dataset-specific citation guidance.

## Project Status and Future Development

DeepCanopy Observatory is under active scientific and technical development.

Current and future research priorities include:

- Completion of historical environmental archives.
- Continued automated environmental monitoring.
- Completion of regional CDR reconstruction.
- Expansion of contemporary CDR datasets.
- Independent ecological validation.
- Integration of additional environmental variables.
- Improved scientific reproducibility.
- Versioned research and dataset releases.
- Expanded spatial and statistical analysis.
- Potential geographic expansion beyond the initial Amazon study region.

Archive completeness and development progress depend on data availability, computational resources and scientific review.

## Support Independent Science

DeepCanopy Observatory is an independent research initiative.

Voluntary sponsorship helps support:

- Scientific computing and processing resources.
- Environmental data preservation.
- Independent scientific research.
- Amazon field expeditions.
- Research equipment.
- Scientific software development.
- Documentary production.
- Accessible environmental science communication.

Publicly available scientific datasets and observatory tools remain accessible regardless of financial contribution.

Sponsorship does not confer ownership of research, authorship rights or influence over scientific findings.

[Become a GitHub Sponsor](https://github.com/sponsors/geologyin5)

[Support DeepCanopy on Ko-fi](https://ko-fi.com/deepcanopy)

[Supporters and Acknowledgements](https://observatory.deepcanopystudio.com/support.html)

## Feedback and Collaboration

Scientific feedback, methodological suggestions, reproducible bug reports and potential research collaboration inquiries are welcome.

Please use GitHub Issues when reporting technical or data-related problems. Where possible, include the relevant dataset, observation period, location, source revision and steps required to reproduce the issue.

## About the Founder

**Sarah Delgado**

Environmental science researcher, science communicator and founder of DeepCanopy Studio and DeepCanopy Observatory.

My research interests include tropical forest dynamics, ecological resistance, remote sensing, GIS, environmental monitoring and the long-term study of the Brazilian Amazon.

Through scientific research, field expeditions, environmental photography and documentary filmmaking, I aim to contribute to a greater understanding of environmental change while making science more accessible.

**Website:** https://deepcanopystudio.com/

**Observatory:** https://observatory.deepcanopystudio.com/

**Email:** geologyin5@gmail.com

---

*Independent research. Accessible environmental data. A growing record of a changing world.*
