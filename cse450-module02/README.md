# CSE 450 · Module 02 — Targeted Marketing Project

Implementation of the [Module 02 project](https://byui-cse.github.io/cse450-course/module-02/project.html): predict which bank customers will subscribe to a term deposit and answer the stakeholders' questions.

| File | What it is |
|---|---|
| `module02_targeted_marketing.ipynb` | Executed notebook: exploration, decision tree + ensembles, F1-tuned thresholds, consumer-confidence segment models, model persistence, holdout predictions, findings summary (§10). Loads data from the course URLs, so it runs as-is in Google Colab. |
| `team_predictions.csv` | Holdout predictions: single `predictions` column, 4,119 rows (1 = contact). |
| `models/*.pkl` | Trained models (pickle protocol 5). Each is a dict with `model`, `threshold`, `feature_columns`, `notes`. `final_model_all_data.pkl` is the production model. |
| `build_notebook.py` | Generates the notebook from source; re-run to regenerate. |

Test-set results (20% stratified holdout of `bank.csv`):

| Model | F1 | Precision | Recall | ROC AUC |
|---|---|---|---|---|
| Decision tree (pruned) | 0.488 | 0.463 | 0.517 | 0.788 |
| Random forest | 0.506 | 0.470 | 0.548 | 0.797 |
| **Gradient boosting** | **0.512** | 0.458 | 0.580 | 0.804 |

Load a saved model:

```python
import pickle
bundle = pickle.load(open("models/final_model_all_data.pkl", "rb"))
# X = prepare_features(new_df, columns=bundle["feature_columns"])  (function defined in the notebook)
# calls = bundle["model"].predict_proba(X)[:, 1] >= bundle["threshold"]
```

Rebuild: `pip install scikit-learn pandas matplotlib seaborn nbformat nbconvert ipykernel`, then
`python build_notebook.py && jupyter nbconvert --to notebook --execute --inplace module02_targeted_marketing.ipynb` (~6 min).
