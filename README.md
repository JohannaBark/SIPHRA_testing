# SIPHRA Testing

A collection of tools, Python modules, and Jupyter notebooks for acquiring, converting, processing, visualising, and analysing data from SIPHRA detector systems. This analysis is part of the testing for the BGO Spectrometer Unit of the COMCUBE-S mission being developed at KTH, Stockholm.

## Repository contents

| Directory / file | Purpose |
|---|---|
| `siphractrl/` | SIPHRA hardware control, register definitions, configuration utilities, and acquisition command-line programs. |
| `file_converters/` | Decoders and converters for SIPHRA binary `.dat` data, including CSV and pickle conversion workflows. |
| `processing/` | Acquisition data access classes, metadata loading, and matched/coincident acquisition processing. |
| `analysis/` | ROOT-based fitting, calibration, background-subtraction, and timing-analysis functions. |
| `visualization/` | Plotting helpers, including histogram display and SiPM pixel heat maps. |
| `notebooks/` | Jupyter notebooks for detector tests, comparisons, calibration, energy resolution, timing, background subtraction, and other investigations. |
| `data/test_data/` | Small example `.dat` files tracked in the repository. |
