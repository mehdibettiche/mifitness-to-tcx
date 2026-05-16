import pandas as pd
import json
import os
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
import numpy as np
from urllib.parse import urlparse
import shutil
import math
import requests

# --- CONFIGURATION ---
GPX_DIR = "gpx_data"
OUTPUT_DIR = "tcx_export"
ZIP_NAME = "mifitness_export_final.zip"
# ---------------------

def haversine(lat1, lon1, lat2, lon2):
    R = 6371000 
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi, dlambda = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dphi/2)**2 + math.cos(phi1)*math.cos(phi2)*math.sin(dlambda/2)**2
    return 2 * R * math.atan2(math.sqrt(a), math.sqrt(1-a))

def get_closest_hr(timestamp, hr_timestamps, hr_values):
    if len(hr_timestamps) == 0: return None
    idx = np.searchsorted(hr_timestamps, timestamp)
    if idx == 0: closest_time, closest_hr = hr_timestamps[0], hr_values[0]
    elif idx == len(hr_timestamps): closest_time, closest_hr = hr_timestamps[-1], hr_values[-1]
    else:
        b, a = hr_timestamps[idx-1], hr_timestamps[idx]
        if timestamp - b < a - timestamp: closest_time, closest_hr = b, hr_values[idx-1]
        else: closest_time, closest_hr = a, hr_values[idx]
    return int(closest_hr) if abs(timestamp - closest_time) <= 300 else None

def convert_gpx_to_tcx(gpx_path, tcx_path, sport_type, start_time_str, summary, hr_ts, hr_vals):
    try:
        tree = ET.parse(gpx_path)
        root = tree.getroot()
    except: return False

    nodes = []
    for tag in [".//{http://www.topografix.com/GPX/1/1}trkpt", ".//trkpt"]:
        nodes = root.findall(tag)
        if nodes: break
    if not nodes: return False

    tcx = ET.Element("TrainingCenterDatabase", {
        "xmlns": "http://www.garmin.com/xmlschemas/TrainingCenterDatabase/v2",
        "xmlns:xsi": "http://www.w3.org/2001/XMLSchema-instance",
        "xsi:schemaLocation": "http://www.garmin.com/xmlschemas/TrainingCenterDatabase/v2 http://www.garmin.com/xmlschemas/TrainingCenterDatabasev2.xsd"
    })
    act_node = ET.SubElement(ET.SubElement(tcx, "Activities"), "Activity", 
                            {"Sport": "Running" if "run" in sport_type.lower() else "Biking"})
    ET.SubElement(act_node, "Id").text = start_time_str
    
    lap = ET.SubElement(act_node, "Lap", {"StartTime": start_time_str})
    ET.SubElement(lap, "TotalTimeSeconds").text = str(summary.get('duration', 0))
    ET.SubElement(lap, "DistanceMeters").text = str(summary.get('distance', 0))
    ET.SubElement(lap, "Calories").text = str(summary.get('calories', 0))
    
    for key, xml_tag in [('max_hrm', 'MaximumHeartRateBpm'), ('avg_hrm', 'AverageHeartRateBpm')]:
        if summary.get(key):
            node = ET.SubElement(lap, xml_tag)
            ET.SubElement(node, "Value").text = str(int(summary[key]))

    ET.SubElement(lap, "Intensity").text = "Active"
    ET.SubElement(lap, "TriggerMethod").text = "Manual"
    track = ET.SubElement(lap, "Track")
    
    total_dist, prev_pt = 0.0, None
    avg_cad = summary.get('avg_cadence')
    
    for pt in nodes:
        lat, lon = float(pt.get("lat")), float(pt.get("lon"))
        time_node = next((c for c in pt if c.tag.split('}')[-1] == 'time'), None)
        if time_node is None: continue
        
        tp = ET.SubElement(track, "Trackpoint")
        ET.SubElement(tp, "Time").text = time_node.text
        pos = ET.SubElement(tp, "Position")
        ET.SubElement(pos, "LatitudeDegrees").text = f"{lat:.7f}"
        ET.SubElement(pos, "LongitudeDegrees").text = f"{lon:.7f}"
        
        if prev_pt: total_dist += haversine(prev_pt[0], prev_pt[1], lat, lon)
        ET.SubElement(tp, "DistanceMeters").text = f"{total_dist:.1f}"
        prev_pt = (lat, lon)
        
        hr = get_closest_hr(int(datetime.strptime(time_node.text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()), hr_ts, hr_vals)
        if hr:
            h_node = ET.SubElement(tp, "HeartRateBpm")
            ET.SubElement(h_node, "Value").text = str(hr)
        if avg_cad: ET.SubElement(tp, "Cadence").text = str(int(avg_cad))
            
    creator = ET.SubElement(act_node, "Creator", {"xsi:type": "Device_t"})
    ET.SubElement(creator, "Name").text = "MiFitness Converter"

    out_tree = ET.ElementTree(tcx)
    try: ET.indent(out_tree, space=" ", level=0)
    except: pass
    out_tree.write(tcx_path, encoding="utf-8", xml_declaration=True)
    return True

def main():
    os.makedirs(GPX_DIR, exist_ok=True)
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    # 1. Find CSVs
    print("Finding data files...")
    sport_files = [f for f in os.listdir() if "sport_record" in f]
    fitness_files = [f for f in os.listdir() if "fitness_data" in f]
    track_files = [f for f in os.listdir() if "sport_track_data" in f]

    if not sport_files or not fitness_files or not track_files:
        print("Error: Required CSV files not found in the current directory.")
        return

    df_sport = pd.read_csv(sport_files[0])
    df_track = pd.read_csv(track_files[0])
    df_fit = pd.read_csv(fitness_files[0])

    # 2. Process HR
    print("Pre-processing heart rate...")
    hr_df = df_fit[df_fit['Key'] == 'heart_rate'].copy()
    hr_df['bpm'] = hr_df['Value'].apply(lambda x: json.loads(x).get('bpm'))
    hr_df = hr_df[['Time', 'bpm']].sort_values('Time').dropna()
    hr_ts, hr_vals = hr_df['Time'].values, hr_df['bpm'].values

    # 3. Download & Convert
    print("Processing workouts...")
    count = 0
    for _, row in df_sport.iterrows():
        match = df_track[df_track['Time'] == row['Time']]
        if match.empty: continue
        
        url = match.iloc[0]['GPX']
        fname = os.path.basename(urlparse(url).path)
        gpx_p = os.path.join(GPX_DIR, fname)
        
        if not os.path.exists(gpx_p):
            try:
                # print(f"Downloading {fname}...")
                r = requests.get(url)
                r.raise_for_status()
                with open(gpx_p, "wb") as f: f.write(r.content)
            except Exception as e:
                print(f"Failed to download {fname}: {e}")
                continue
        
        start_dt = datetime.fromtimestamp(row['Time'], tz=timezone.utc)
        tcx_f = f"{start_dt.strftime('%Y%m%d_%H%M%S')}_{row['Key']}.tcx"
        
        try:
            summary = json.loads(row['Value'])
        except:
            summary = {}

        if convert_gpx_to_tcx(gpx_p, os.path.join(OUTPUT_DIR, tcx_f), row['Key'], 
                              start_dt.strftime("%Y-%m-%dT%H:%M:%SZ"), summary, hr_ts, hr_vals):
            count += 1

    print(f"Done! Converted {count} files.")
    shutil.make_archive(ZIP_NAME.replace(".zip", ""), 'zip', OUTPUT_DIR)
    print(f"ZIP created: {ZIP_NAME}")

if __name__ == "__main__":
    main()
