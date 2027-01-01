import os, json, pathlib
import certifi, pandas as pd
from dotenv import load_dotenv
from pymongo import MongoClient

load_dotenv()
db = MongoClient(os.environ["MONGODB_URI"], tlsCAFile=certifi.where(),
                 serverSelectionTimeoutMS=20000)["sunspot"]
cal = json.loads(pathlib.Path("models/calibration.json").read_text())

m = pd.read_csv("data/compare.csv", parse_dates=["date"]).sort_values("date")
m["sn_calibrated"] = cal["w_spots"] * m["spots"] + cal["w_groups"] * m["groups"] + cal["intercept"]
m["date"] = m["date"].dt.strftime("%Y-%m-%d")
docs = m[["date", "spots", "groups", "est_sn", "sn_calibrated", "sn"]].to_dict("records")

db.validation.delete_many({})
db.validation.insert_many(docs)
print("validation rows saved:", db.validation.count_documents({}))