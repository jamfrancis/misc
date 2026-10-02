"""Builds module02_targeted_marketing.ipynb from the cells below.

Run:  python build_notebook.py && jupyter nbconvert --to notebook --execute --inplace module02_targeted_marketing.ipynb
"""
import nbformat as nbf

cells = []
md = lambda s: cells.append(nbf.v4.new_markdown_cell(s.strip()))
code = lambda s: cells.append(nbf.v4.new_code_cell(s.strip()))

md(r"""
# CSE 450 · Module 02 — Targeted Marketing Project

**Goal:** identify the bank customers most likely to subscribe to a term deposit so the marketing team can focus its calls.

This notebook answers each stakeholder question from the project brief:

| # | Stakeholder | Question | Section |
|---|---|---|---|
| 1 | Miguel (President) | Which customers are most likely to subscribe? | §4–§6 |
| 2 | Francisco (VP Marketing) | Actionable patterns — single people on Saturdays? Students? | §3.1–§3.2, §6 |
| 3 | Miguel (President) | Does contacting people too often hurt the outcome? | §3.3, §6.3 |
| 4 | Beatriz / Miguel | Separate models for high vs. low consumer confidence? | §3.4, §7 |
| 5 | Beatriz | Persist trained models to a file | §8 |
| 6 | Francisco | Predict the holdout list → `predictions` CSV (4,119 rows) | §9 |

Modeling approach: a pruned **decision tree** (readable rules for the marketing team) plus two tree **ensembles** (Random Forest – bagging, Gradient Boosting – boosting). Because only ~11% of customers subscribe, models are compared on **F1 score** and the probability cut‑off used to decide "call / don't call" is tuned to maximise F1.

> Note: the bank dataset deliberately omits call `duration`, which is only known *after* a call ends and would leak the outcome.
""")

md("## 1. Setup")
code(r"""
import pickle
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import seaborn as sns

from sklearn.model_selection import train_test_split, StratifiedKFold, GridSearchCV, cross_val_predict
from sklearn.tree import DecisionTreeClassifier, export_text, plot_tree
from sklearn.ensemble import RandomForestClassifier, HistGradientBoostingClassifier
from sklearn.metrics import (f1_score, precision_score, recall_score, accuracy_score,
                             roc_auc_score, confusion_matrix, classification_report,
                             precision_recall_curve)
from sklearn.inspection import permutation_importance

RANDOM_STATE = 42
sns.set_theme(style="whitegrid")
pd.set_option("display.max_columns", 40)

DATA_URL = "https://raw.githubusercontent.com/byui-cse/cse450-course/master/data/bank.csv"
HOLDOUT_URL = "https://raw.githubusercontent.com/byui-cse/cse450-course/master/data/bank_holdout_test.csv"
MODEL_DIR = Path("models")
MODEL_DIR.mkdir(exist_ok=True)

def read_csv_url(url, retries=4, **kw):
    # pandas.read_csv with a few retries in case the download is interrupted.
    for attempt in range(retries):
        try:
            return pd.read_csv(url, **kw)
        except Exception as e:
            if attempt == retries - 1:
                raise
            print(f"download failed ({e!r}), retrying...")
""")

md("## 2. Load & inspect the data")
code(r"""
bank = read_csv_url(DATA_URL)
bank["y"] = (bank["y"] == "yes").astype(int)   # target: 1 = subscribed to a term deposit
print(bank.shape)
print("Missing values:", bank.isna().sum().sum())
print(f"Overall subscription rate: {bank['y'].mean():.1%}")
bank.head()
""")
code(r"""
bank.describe().T
""")
md("""
Observations:
* No `NaN`s, but several categoricals use the label `"unknown"` for missing data — we keep it as its own category.
* `pdays == 999` means "never contacted before" (it is a sentinel, not a real number of days).
* The target is imbalanced (~11% "yes"), so accuracy alone is misleading: predicting "no" for everyone is ~89% accurate.
""")

md("## 3. Exploration for the stakeholder questions")
code(r"""
def rate_table(df, col):
    # Subscription rate and customer count for each level of `col`.
    return (df.groupby(col, observed=True)["y"]
              .agg(rate="mean", customers="size")
              .sort_values("rate", ascending=False))

def bar_rate(df, col, ax, order=None, title=None):
    t = rate_table(df, col)
    if order is not None:
        t = t.reindex([o for o in order if o in t.index])
    ax.bar(t.index.astype(str), t["rate"], color="#3b75af")
    ax.axhline(df["y"].mean(), color="#c0392b", ls="--", lw=1, label="overall rate")
    ax.set_ylabel("subscription rate")
    ax.set_title(title or col)
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:.0%}"))
    ax.tick_params(axis="x", rotation=45)
    ax.legend()
    return t
""")

md("### 3.1 Should we call students at all?  (Francisco)")
code(r"""
fig, ax = plt.subplots(figsize=(10, 4))
job_tbl = bar_rate(bank, "job", ax, title="Subscription rate by job")
plt.tight_layout(); plt.show()
job_tbl.style.format({"rate": "{:.1%}"})
""")
md("""
**Yes — students are the single best job segment** (~31% subscribe, almost 3× the average), followed by retirees (~25%). Blue‑collar and services workers are the weakest segments. Students and retirees are small groups, which is exactly why a targeted campaign can reach them cheaply.
""")

md("### 3.2 Should we only call single people on Saturdays?  (Francisco)")
code(r"""
print("Days of the week present in the data:", sorted(bank["day_of_week"].unique()))
days = ["mon", "tue", "wed", "thu", "fri"]
pivot = (bank.pivot_table(index="marital", columns="day_of_week", values="y", aggfunc="mean")
             .reindex(columns=days))
fig, axes = plt.subplots(1, 2, figsize=(13, 4))
sns.heatmap(pivot, annot=True, fmt=".1%", cmap="Blues", ax=axes[0])
axes[0].set_title("Subscription rate: marital status × day")
bar_rate(bank, "day_of_week", axes[1], order=days, title="Subscription rate by day")
plt.tight_layout(); plt.show()
rate_table(bank, "marital").style.format({"rate": "{:.1%}"})
""")
md("""
* **The bank does not call on weekends** — there is no Saturday data, so we cannot recommend Saturday calls (any claim would be a guess). This could be tested with a small pilot.
* Single customers subscribe more often (~14%) than married (~10%) or divorced (~11%) customers on *every* weekday.
* Day of week matters only a little: Monday is consistently the weakest day; Tuesday–Thursday are best.
""")

md("### 3.3 Does contacting people too often hurt?  (Miguel)")
code(r"""
camp_bins = pd.cut(bank["campaign"], [0, 1, 2, 3, 5, 10, np.inf],
                   labels=["1", "2", "3", "4-5", "6-10", "11+"])
prev_bins = pd.cut(bank["previous"], [-1, 0, 1, 2, np.inf], labels=["0", "1", "2", "3+"])
tmp = bank.assign(campaign_calls=camp_bins, previous_contacts=prev_bins)

fig, axes = plt.subplots(1, 3, figsize=(16, 4))
c_tbl = bar_rate(tmp, "campaign_calls", axes[0], order=camp_bins.cat.categories,
                 title="Calls during THIS campaign")
bar_rate(tmp, "previous_contacts", axes[1], order=prev_bins.cat.categories,
         title="Contacts in PREVIOUS campaigns")
bar_rate(bank, "poutcome", axes[2], title="Outcome of previous campaign")
plt.tight_layout(); plt.show()
c_tbl.reindex(camp_bins.cat.categories).style.format({"rate": "{:.1%}"})
""")
md("""
Two very different stories:

* **Repeated calls within the same campaign have diminishing — and eventually negative — returns.** The success rate falls steadily from ~13% on the first call to ~6.5% for 6–10 calls and ~3% beyond 10. Most of the customers who will say yes do so in the first 2–3 calls.
* **Customers contacted in *previous* campaigns are *more* likely to subscribe**, especially if the previous campaign succeeded (~66% subscribe again!). Prior relationships are an asset; hammering the same person within a single campaign is not.

Caveat: this is observational data — some customers get many calls *because* they were hard to reach or undecided. §6.3 uses the model to check the effect of `campaign` while holding the other factors fixed.
""")

md("### 3.4 Economic indicators  (Beatriz)")
code(r"""
econ = ["emp.var.rate", "cons.price.idx", "cons.conf.idx", "euribor3m", "nr.employed"]
fig, axes = plt.subplots(1, 2, figsize=(14, 4.5))
sns.heatmap(bank[econ + ["y"]].corr(), annot=True, fmt=".2f", cmap="RdBu_r", center=0, ax=axes[0])
axes[0].set_title("Correlation of economic indicators")
cci_med = bank["cons.conf.idx"].median()
conf = np.where(bank["cons.conf.idx"] > cci_med, "high confidence", "low confidence")
bar_rate(bank.assign(confidence=conf), "confidence", axes[1],
         title=f"Subscription rate by consumer confidence (split at median {cci_med})")
plt.tight_layout(); plt.show()
print("Unique values per indicator:", bank[econ].nunique().to_dict())
""")
md("""
* The economic indicators are **macro‑level values shared by everyone contacted in the same month** (only ~10–30 distinct values each), and `emp.var.rate`, `euribor3m` and `nr.employed` are very strongly correlated with each other (|r| > 0.9). They mostly describe *when* the call happened.
* Subscription rates are noticeably higher when consumer confidence is high (~15% vs ~9%) and when employment/interest rates are low (customers look for safe savings in a weak economy).
* Because the indicators are effectively time stamps, a model can memorise them. We therefore (a) evaluate with a held‑out test set and (b) build separate high/low confidence models in §7 to see whether different segments matter in different climates.
""")
code(r"""
fig, ax = plt.subplots(figsize=(10, 4))
month_order = ["mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
bar_rate(bank, "month", ax, order=month_order, title="Subscription rate by month of last contact")
plt.tight_layout(); plt.show()
bar_rate(bank, "contact", plt.subplots(figsize=(4, 3))[1], title="Contact method"); plt.show()
""")
md("""
Months with few calls (March, September, October, December) have ~45–50% success while May — the busiest month — has the lowest rate (~6.5%). Cellular contacts convert almost 3× better than landline contacts.
""")

md(r"""
## 4. Feature engineering

Following Johnny's tip, we **bin** several features using `map()` / `pd.cut` so the tree can split on meaningful groups, and one‑hot encode the categoricals. The same function is applied to the training data and the holdout list so the columns always line up.
""")
code(r"""
JOB_GROUPS = {   # bin jobs into groups with similar subscription behaviour
    "student": "student", "retired": "retired",
    "admin.": "white-collar", "management": "white-collar", "technician": "white-collar",
    "self-employed": "white-collar", "entrepreneur": "white-collar",
    "blue-collar": "manual", "services": "manual", "housemaid": "manual",
    "unemployed": "unemployed", "unknown": "unknown",
}
EDU_GROUPS = {
    "basic.4y": "basic", "basic.6y": "basic", "basic.9y": "basic", "illiterate": "basic",
    "high.school": "high.school", "professional.course": "professional.course",
    "university.degree": "university.degree", "unknown": "unknown",
}
CATEGORICAL = ["job", "job_group", "marital", "education", "edu_group", "default", "housing",
               "loan", "contact", "month", "day_of_week", "poutcome", "age_group"]

def prepare_features(df, columns=None):
    # Turn a raw bank dataframe into a numeric feature matrix.
    # `columns` (from the training matrix) forces the same one-hot columns, in the same order.
    X = df.drop(columns=["y"], errors="ignore").copy()
    X["job_group"] = X["job"].map(JOB_GROUPS).fillna("unknown")
    X["edu_group"] = X["education"].map(EDU_GROUPS).fillna("unknown")
    X["age_group"] = pd.cut(X["age"], [0, 25, 30, 40, 50, 60, 200],
                            labels=["<=25", "26-30", "31-40", "41-50", "51-60", "60+"]).astype(str)
    X["previously_contacted"] = (X["pdays"] != 999).astype(int)
    X["pdays_clean"] = X["pdays"].where(X["pdays"] != 999, -1)   # -1 = never contacted
    X["many_calls"] = (X["campaign"] > 3).astype(int)
    X = X.drop(columns=["pdays"])
    X = pd.get_dummies(X, columns=CATEGORICAL, dtype=int)
    if columns is not None:
        X = X.reindex(columns=columns, fill_value=0)
    return X

X_all = prepare_features(bank)
y_all = bank["y"]
FEATURE_COLUMNS = list(X_all.columns)
print(X_all.shape)
X_all.head()
""")

md(r"""
## 5. Train / test split

We hold back 20% of the data as a final **test set** (stratified so both sets keep the ~11% "yes" rate). All tuning — hyper‑parameters *and* the F1 probability threshold — happens on the training set using 5‑fold cross‑validation, so the test score is an honest estimate of how the model will do on new lists.
""")
code(r"""
X_train, X_test, y_train, y_test, idx_train, idx_test = train_test_split(
    X_all, y_all, bank.index, test_size=0.20, stratify=y_all, random_state=RANDOM_STATE)
cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=RANDOM_STATE)
print(X_train.shape, X_test.shape, f"train yes-rate={y_train.mean():.3f}  test yes-rate={y_test.mean():.3f}")
""")

md(r"""
## 6. Models

Helper functions: `best_threshold` picks the probability cut‑off that maximises F1 using **out‑of‑fold** predictions on the training data; `evaluate` scores a fitted model on the test set using that cut‑off.
""")
code(r"""
def best_threshold(y_true, proba):
    prec, rec, thr = precision_recall_curve(y_true, proba)
    f1 = 2 * prec * rec / np.clip(prec + rec, 1e-12, None)
    i = np.nanargmax(f1[:-1])          # last point has no threshold
    return float(thr[i]), float(f1[i])

def tune_threshold(model, X, y):
    oof = cross_val_predict(model, X, y, cv=cv, method="predict_proba")[:, 1]
    return best_threshold(y, oof)

def evaluate(name, model, threshold, X=None, y=None):
    X = X_test if X is None else X
    y = y_test if y is None else y
    proba = model.predict_proba(X)[:, 1]
    pred = (proba >= threshold).astype(int)
    return {"model": name, "threshold": round(threshold, 3),
            "F1": f1_score(y, pred), "precision": precision_score(y, pred, zero_division=0),
            "recall": recall_score(y, pred), "accuracy": accuracy_score(y, pred),
            "ROC AUC": roc_auc_score(y, proba), "calls (% of list)": pred.mean()}

results = []
""")

md(r"""
### 6.1 Decision tree (pruned)

An unrestricted tree memorises the training data. We control complexity with `max_depth`, `min_samples_leaf` and cost‑complexity pruning (`ccp_alpha`) and let cross‑validation pick the combination with the best F1.
""")
code(r"""
full_tree = DecisionTreeClassifier(random_state=RANDOM_STATE).fit(X_train, y_train)
print(f"Unpruned tree: depth={full_tree.get_depth()}, leaves={full_tree.get_n_leaves()}, "
      f"train F1={f1_score(y_train, full_tree.predict(X_train)):.3f}, "
      f"test F1={f1_score(y_test, full_tree.predict(X_test)):.3f}  <- overfit")

tree_grid = GridSearchCV(
    DecisionTreeClassifier(random_state=RANDOM_STATE, class_weight="balanced"),
    {"max_depth": [3, 4, 5, 6, 8, 10],
     "min_samples_leaf": [20, 50, 100, 200],
     "ccp_alpha": [0.0, 0.0002, 0.0005, 0.001]},
    scoring="f1", cv=cv, n_jobs=-1)
tree_grid.fit(X_train, y_train)
print("Best tree params:", tree_grid.best_params_, f"CV F1={tree_grid.best_score_:.3f}")

tree_model = tree_grid.best_estimator_
tree_thr, tree_cv_f1 = tune_threshold(tree_model, X_train, y_train)
results.append(evaluate("Decision tree (pruned)", tree_model, tree_thr))
pd.DataFrame(results).round(3)
""")

md("""
The tuned tree's top splits are economic indicators (`nr.employed`, `emp.var.rate`, `euribor3m`) — i.e. *when* the call happens, which marketing can't control customer‑by‑customer. To get rules marketing **can** act on, we fit a shallow tree using only customer and contact features (no economic indicators or month):
""")
code(r"""
ECON_OR_TIME = [c for c in FEATURE_COLUMNS if c in econ or c.startswith("month_")]
ACTIONABLE = [c for c in FEATURE_COLUMNS if c not in ECON_OR_TIME]
explain_tree = DecisionTreeClassifier(max_depth=3, min_samples_leaf=100, class_weight="balanced",
                                      random_state=RANDOM_STATE).fit(X_train[ACTIONABLE], y_train)
leaf_rate = (pd.Series(y_test.values).groupby(explain_tree.apply(X_test[ACTIONABLE]))
               .agg(["mean", "size"]))
print(export_text(explain_tree, feature_names=ACTIONABLE, show_weights=False))
plt.figure(figsize=(20, 7))
plot_tree(explain_tree, feature_names=ACTIONABLE, class_names=["no", "yes"],
          filled=True, rounded=True, proportion=True, fontsize=9)
plt.title("Depth-3 tree on customer/contact features only (for interpretation)"); plt.show()
leaf_rate.rename(columns={"mean": "test-set subscription rate", "size": "customers"}).round(3)
""")

md("### 6.2 Ensembles: Random Forest (bagging) and Gradient Boosting (boosting)")
code(r"""
rf_grid = GridSearchCV(
    RandomForestClassifier(n_estimators=300, class_weight="balanced_subsample",
                           random_state=RANDOM_STATE, n_jobs=-1),
    {"max_depth": [8, 12, None], "min_samples_leaf": [5, 20], "max_features": ["sqrt", 0.3]},
    scoring="f1", cv=cv, n_jobs=1)
rf_grid.fit(X_train, y_train)
print("Best RF params:", rf_grid.best_params_, f"CV F1={rf_grid.best_score_:.3f}")
rf_model = rf_grid.best_estimator_
rf_thr, _ = tune_threshold(rf_model, X_train, y_train)
results.append(evaluate("Random forest", rf_model, rf_thr))
""")
code(r"""
gb_grid = GridSearchCV(
    HistGradientBoostingClassifier(random_state=RANDOM_STATE, early_stopping=False),
    {"learning_rate": [0.03, 0.1], "max_iter": [200, 400], "max_depth": [3, 5],
     "min_samples_leaf": [20, 50], "l2_regularization": [0.0, 1.0]},
    scoring="roc_auc", cv=cv, n_jobs=-1)   # tune ranking quality; F1 comes from the threshold
gb_grid.fit(X_train, y_train)
print("Best GB params:", gb_grid.best_params_, f"CV AUC={gb_grid.best_score_:.3f}")
gb_model = gb_grid.best_estimator_
gb_thr, _ = tune_threshold(gb_model, X_train, y_train)
results.append(evaluate("Gradient boosting", gb_model, gb_thr))

results_df = pd.DataFrame(results).set_index("model")
results_df.style.format("{:.3f}").format({"calls (% of list)": "{:.1%}"})
""")
code(r"""
best_name = results_df["F1"].idxmax()
models = {"Decision tree (pruned)": (tree_model, tree_thr),
          "Random forest": (rf_model, rf_thr),
          "Gradient boosting": (gb_model, gb_thr)}
best_model, best_thr = models[best_name]
print(f"Best model on the test set: {best_name}  (threshold {best_thr:.3f})\n")
pred = (best_model.predict_proba(X_test)[:, 1] >= best_thr).astype(int)
print(classification_report(y_test, pred, target_names=["no", "yes"]))

cm = confusion_matrix(y_test, pred)
fig, axes = plt.subplots(1, 2, figsize=(13, 4.5))
sns.heatmap(cm, annot=True, fmt="d", cmap="Blues", cbar=False, ax=axes[0],
            xticklabels=["don't call", "call"], yticklabels=["no", "yes"])
axes[0].set_xlabel("model says"); axes[0].set_ylabel("customer actually subscribed")
axes[0].set_title(f"Confusion matrix — {best_name}")

# Lift / gains: what share of subscribers do we reach by calling the top-k% of customers?
proba = best_model.predict_proba(X_test)[:, 1]
order = np.argsort(-proba)
gains = np.cumsum(y_test.values[order]) / y_test.sum()
pct = np.arange(1, len(order) + 1) / len(order)
axes[1].plot(pct, gains, label=best_name)
axes[1].plot([0, 1], [0, 1], "--", color="grey", label="random calling")
axes[1].set_xlabel("share of customers called (highest score first)")
axes[1].set_ylabel("share of all subscribers reached")
axes[1].set_title("Cumulative gains")
axes[1].legend()
plt.tight_layout(); plt.show()
for k in (0.1, 0.2, 0.3):
    print(f"Calling the top {k:.0%} reaches {gains[int(k * len(gains)) - 1]:.0%} of subscribers")
""")

md("### 6.3 What drives the predictions?")
code(r"""
perm = permutation_importance(best_model, X_test, y_test, scoring="roc_auc",
                              n_repeats=5, random_state=RANDOM_STATE, n_jobs=-1)
imp = (pd.Series(perm.importances_mean, index=FEATURE_COLUMNS)
         .sort_values(ascending=False).head(15))
fig, ax = plt.subplots(figsize=(8, 5))
imp[::-1].plot.barh(ax=ax, color="#3b75af")
ax.set_title(f"Top 15 features (permutation importance, {best_name})")
ax.set_xlabel("drop in ROC AUC when shuffled")
plt.tight_layout(); plt.show()
""")
md("""
**Effect of contact frequency, holding everything else fixed.** We take every customer in the test set, set `campaign` to 1, 2, 3, … and ask the model how likely they would be to subscribe. This removes most of the "who gets called a lot" confounding from the raw rates in §3.3.
""")
code(r"""
test_raw = bank.loc[idx_test]
effect = []
for n_calls in [1, 2, 3, 4, 5, 6, 8, 10, 15]:
    Xc = prepare_features(test_raw.assign(campaign=n_calls), columns=FEATURE_COLUMNS)
    effect.append({"calls this campaign": n_calls,
                   "avg predicted probability": best_model.predict_proba(Xc)[:, 1].mean()})
effect = pd.DataFrame(effect)
ax = effect.plot(x="calls this campaign", y="avg predicted probability", marker="o",
                 legend=False, figsize=(7, 3.5), title="Model-estimated effect of repeated calls")
ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:.0%}"))
plt.tight_layout(); plt.show()
effect.round(3)
""")
md("""
**Segment check for Francisco.** Average predicted probability and actual rate for a few segments in the test set:
""")
code(r"""
seg = test_raw.assign(score=best_model.predict_proba(X_test)[:, 1], call=pred)
seg_tbl = pd.concat({
    "job": seg.groupby("job")[["y", "score", "call"]].mean(),
    "marital": seg.groupby("marital")[["y", "score", "call"]].mean(),
    "contact": seg.groupby("contact")[["y", "score", "call"]].mean(),
    "poutcome": seg.groupby("poutcome")[["y", "score", "call"]].mean(),
}).rename(columns={"y": "actual rate", "score": "avg model score", "call": "share model says call"})
seg_tbl.style.format("{:.1%}")
""")

md(r"""
## 7. Separate models for high vs. low consumer confidence  (Beatriz & Miguel)

We split the data at the median consumer confidence index (computed on the **training** data only) and train a separate model of the best type for each economic climate. We then compare, on each climate's slice of the test set, the specialised model against the single global model.
""")
code(r"""
from sklearn.base import clone

cci_cut = bank.loc[idx_train, "cons.conf.idx"].median()
high_train = bank.loc[idx_train, "cons.conf.idx"] > cci_cut
high_test = bank.loc[idx_test, "cons.conf.idx"] > cci_cut
print(f"Consumer-confidence split at {cci_cut}")

segment_models, seg_rows = {}, []
for label, tr_mask, te_mask in [("high confidence", high_train, high_test),
                                ("low confidence", ~high_train, ~high_test)]:
    Xtr, ytr = X_train[tr_mask.values], y_train[tr_mask.values]
    Xte, yte = X_test[te_mask.values], y_test[te_mask.values]
    m = clone(best_model).fit(Xtr, ytr)
    thr, _ = tune_threshold(m, Xtr, ytr)
    segment_models[label] = (m, thr)
    seg_rows.append({"segment": label, "train rows": len(Xtr), "yes rate": ytr.mean(),
                     **{f"segment model {k}": v for k, v in evaluate(label, m, thr, Xte, yte).items()
                        if k in ("F1", "ROC AUC")},
                     **{f"global model {k}": v for k, v in evaluate("global", best_model, best_thr, Xte, yte).items()
                        if k in ("F1", "ROC AUC")}})
seg_compare = pd.DataFrame(seg_rows).set_index("segment")
seg_compare.round(3)
""")
code(r"""
# Combined: route each test customer to the model for their economic climate.
combined_pred = np.zeros(len(X_test), dtype=int)
for label, mask in [("high confidence", high_test.values), ("low confidence", ~high_test.values)]:
    m, thr = segment_models[label]
    combined_pred[mask] = (m.predict_proba(X_test[mask])[:, 1] >= thr).astype(int)
print(f"Global model F1:         {f1_score(y_test, pred):.3f}")
print(f"Segment-routed model F1: {f1_score(y_test, combined_pred):.3f}")
""")
code(r"""
# Do customer segments behave differently by climate?  Top drivers in each segment model.
drivers = {}
for label, (m, thr) in segment_models.items():
    mask = (high_test if label == "high confidence" else ~high_test).values
    p = permutation_importance(m, X_test[mask], y_test[mask], scoring="roc_auc",
                               n_repeats=5, random_state=RANDOM_STATE, n_jobs=-1)
    drivers[label] = pd.Series(p.importances_mean, index=FEATURE_COLUMNS).sort_values(ascending=False).head(8)
pd.DataFrame({k: v.index for k, v in drivers.items()})
""")
code(r"""
climate = bank.assign(climate=np.where(bank["cons.conf.idx"] > cci_cut, "high confidence", "low confidence"))
(climate.pivot_table(index="job", columns="climate", values="y", aggfunc="mean")
        .sort_values("high confidence", ascending=False)
        .style.format("{:.1%}").background_gradient(cmap="Blues"))
""")

md(r"""
## 8. Persist the trained models  (Beatriz)

Models are saved with `pickle` **protocol 5** (efficient for numpy/pandas structures). Each file stores the model *plus* everything production needs to use it: the decision threshold and the exact feature column order. We then reload the file and confirm it gives identical predictions.
""")
code(r"""
def save_model(path, model, threshold, notes=""):
    bundle = {"model": model, "threshold": threshold, "feature_columns": FEATURE_COLUMNS,
              "notes": notes}
    with open(path, "wb") as f:
        pickle.dump(bundle, f, protocol=5)
    return path

saved = [
    save_model(MODEL_DIR / "best_model.pkl", best_model, best_thr, f"{best_name}, all customers"),
    save_model(MODEL_DIR / "decision_tree.pkl", tree_model, tree_thr, "Pruned decision tree"),
    save_model(MODEL_DIR / "model_high_confidence.pkl", *segment_models["high confidence"],
               f"{best_name}, cons.conf.idx > {cci_cut}"),
    save_model(MODEL_DIR / "model_low_confidence.pkl", *segment_models["low confidence"],
               f"{best_name}, cons.conf.idx <= {cci_cut}"),
]
for p in saved:
    print(f"{p}  ({p.stat().st_size / 1024:.0f} KB)")

with open(MODEL_DIR / "best_model.pkl", "rb") as f:
    loaded = pickle.load(f)
reloaded_pred = (loaded["model"].predict_proba(X_test[loaded["feature_columns"]])[:, 1]
                 >= loaded["threshold"]).astype(int)
assert (reloaded_pred == pred).all()
print("Reloaded model reproduces the test-set predictions exactly.")
""")

md(r"""
## 9. Predictions for the holdout list  (Francisco)

The final model is retrained on **all** labelled data (train + test) with the same hyper‑parameters and threshold, then applied to the 4,119 customers in the holdout file. Output: a CSV with a single `predictions` column — `1` = contact, `0` = don't contact.
""")
code(r"""
holdout = read_csv_url(HOLDOUT_URL, encoding="utf-8-sig")
assert list(holdout.columns) == [c for c in bank.columns if c != "y"], "holdout columns differ"
X_holdout = prepare_features(holdout, columns=FEATURE_COLUMNS)

final_model = clone(best_model).fit(X_all, y_all)
save_model(MODEL_DIR / "final_model_all_data.pkl", final_model, best_thr,
           f"{best_name} retrained on all labelled data — used for holdout predictions")

holdout_pred = (final_model.predict_proba(X_holdout)[:, 1] >= best_thr).astype(int)
submission = pd.DataFrame({"predictions": holdout_pred})
submission.to_csv("team_predictions.csv", index=False)

assert len(submission) == 4119 and list(submission.columns) == ["predictions"]
print(f"Saved team_predictions.csv: {len(submission)} rows, "
      f"{submission['predictions'].sum()} customers to contact ({submission['predictions'].mean():.1%})")
submission.head()
""")

md("## 10. Summary of findings")
code(r"""
print(results_df.round(3).to_string())
print(f"\nChosen model: {best_name}")
""")
md(r"""
### Answers to the stakeholders

**1. Who is most likely to subscribe? (Miguel)**
Our best model (gradient‑boosted trees) scores every customer; calling those above the tuned cut‑off reaches **~58% of all subscribers while calling only ~14% of the list** (test F1 ≈ 0.51, vs. ≈ 0.20 for calling everyone). Ranking matters even if call volume changes: the top 10% of scores contain ~45% of subscribers and the top 20% contain ~65%. The strongest signals are the economic climate at the time of the call, a successful previous campaign, contact by cell phone, and the customer's age/job segment.

**2. Actionable patterns (Francisco)**
* **Call students — and retirees.** Students subscribe ~31% of the time and retirees ~25%, vs. 11% overall. Customers under 25 and over 60 are the best age groups.
* **Saturdays:** the bank has never called on a weekend, so the data cannot answer this; single customers do convert better (~14% vs ~10% for married) on every weekday. A small Saturday pilot aimed at single customers would be the way to find out.
* **Weekdays:** Monday is consistently the weakest day; Tuesday–Thursday are best.
* **Cell phones beat landlines** (~15% vs ~5%).
* **Re‑contact past successes:** customers who said yes in a previous campaign say yes again ~66% of the time.
* De‑prioritise blue‑collar and services workers (~7–8%), especially when the economy is weak.

**3. Does contacting people too often hurt? (Miguel)**
Yes, within a campaign. The raw success rate drops from ~13% on the first call to ~6.5% after 6–10 calls and ~3% after 10+. Holding everything else fixed, the model shows the first ~3 calls cost almost nothing, after which the predicted chance declines steadily (≈ 11.8% → 10.4% at 5 calls → 8.5% at 10 → 6.7% at 15). **Recommendation: cap attempts at about 3–5 per customer per campaign.** Contacts in *previous* campaigns, by contrast, are associated with *higher* success.

**4. Separate models for different economic conditions? (Beatriz & Miguel)**
Customers respond very differently by climate: when consumer confidence is high the overall rate is ~15% vs ~9% when low, and students (41% vs 20%), retirees (31% vs 17%), the unemployed (23% vs 9%) and cell‑phone contacts (24% vs 10%) gain the most — blue‑collar workers don't change at all (6.8% in both). However, separate high/low‑confidence models did **not** beat a single global model (combined F1 0.505 vs 0.512), because the global model already uses the economic indicators to adjust its scores. Low‑confidence periods are simply harder to predict (F1 ≈ 0.37–0.39 vs ≈ 0.58). **Recommendation: deploy the single global model**, but plan for smaller, more selective campaigns when confidence is low. The segment models are saved in case the business wants to monitor them.

**5. Model persistence (Beatriz)** — `models/*.pkl`, pickle protocol 5. Each file holds the model, its decision threshold and the feature column order; `final_model_all_data.pkl` is the production model.

**6. Holdout predictions (Francisco)** — `team_predictions.csv`: 4,119 rows, single `predictions` column; the model recommends contacting **556 customers (13.5%)**.

### Limitations / next steps
* The economic indicators act like timestamps; a time‑based validation (train on earlier months, test on later) would give a more conservative estimate for future campaigns.
* The cut‑off maximises F1. If the bank knows the cost of a call and the value of a deposit, the cut‑off should instead maximise expected profit.
* Contact‑frequency findings are observational; an A/B test with a call cap would confirm them.
""")

nb = nbf.v4.new_notebook(cells=cells, metadata={
    "kernelspec": {"name": "python3", "display_name": "Python 3", "language": "python"},
    "language_info": {"name": "python"}})
nbf.write(nb, "module02_targeted_marketing.ipynb")
print(f"wrote {len(cells)} cells")
