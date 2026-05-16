# MiFitness to TCX Converter (High Fidelity)

Convert Xiaomi MiFitness (Xiaomi Wear) exported running data into high-fidelity TCX files suitable for Coros, Garmin, and Strava.

## Features
- **High Fidelity:** Calculates cumulative distance per trackpoint (fixes issues where Coros shows 0km).
- **Heart Rate Sync:** Merges time-series heart rate data from MiFitness records into the GPS track.
- **Robust:** Handles URLs with special characters and slashes that break standard download scripts.
- **Complete Summaries:** Includes calories, average/max heart rate, and cadence.

## How to use
1. Request your data from the Xiaomi/MiFitness app (Settings -> Privacy → Export data).
2. Download and unzip the MiFitness data package.
3. Place the following files in the same folder as this script:
   - `..._sport_record.csv`
   - `..._fitness_data.csv`
   - `..._sport_track_data.csv`
4. Run the script:
   ```bash
   pip install pandas numpy requests
   python mifitness_to_tcx.py
   ```
5. Your converted files will be in `tcx_export/` and bundled in `mifitness_export_final.zip`.

## License
MIT
