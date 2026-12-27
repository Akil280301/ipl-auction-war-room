"""Train + cross-validate the price model on real recorded auctions.  python scripts/train_price_model.py [data/training_sales.csv]
Export the CSV from the Log page; append real auctions to it. Needs scikit-learn (requirements-data.txt). Reports 5-fold CV error against the rule-based fair value."""
import os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, ROOT); os.chdir(ROOT)
import pandas as pd, ml

df = pd.read_csv(sys.argv[1] if len(sys.argv) > 1 else ml.TRAIN_CSV); r = ml.train_price_model(df)
if not r["ok"]: sys.exit(r["msg"])
print(f"{r['n']} sales | model MAE {r['mae_model']:.0f} lakh vs rule-based {r['mae_rule']:.0f} lakh -> {'model is better' if r['better'] else 'keep the rules for now'}")
print("top features:", ", ".join(f"{k} {v:.0%}" for k, v in r["importance"]))
