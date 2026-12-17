import numpy as np
import pytest

sklearn = pytest.importorskip("sklearn")
from sklearn.ensemble import RandomForestClassifier
from sklearn.tree import DecisionTreeClassifier

from ai_detection.forest import TreeSet


@pytest.fixture(scope="module")
def data():
    rng = np.random.default_rng(0)
    X = rng.normal(size=(400, 12))
    y = (X[:, 0] + 0.5 * X[:, 3] ** 2 + rng.normal(0, 0.5, 400) > 0.6).astype(int)
    return X, y


@pytest.mark.parametrize("make", [
    lambda: DecisionTreeClassifier(max_depth=6, random_state=1),
    lambda: RandomForestClassifier(n_estimators=25, min_samples_leaf=2, random_state=1),
])
def test_matches_sklearn_exactly(data, make, tmp_path):
    X, y = data
    model = make().fit(X, y)
    ts = TreeSet.from_sklearn(model)
    assert np.allclose(ts.predict_proba(X), model.predict_proba(X))
    assert (ts.predict(X) == model.predict(X)).all()
    ts.save(str(tmp_path / "m.npz"))
    again = TreeSet.load(str(tmp_path / "m.npz"))
    assert np.allclose(again.predict_proba(X), model.predict_proba(X))


def test_tree_probs_shape(data):
    X, y = data
    ts = TreeSet.from_sklearn(RandomForestClassifier(n_estimators=7, random_state=0).fit(X, y))
    assert ts.tree_probs(X[:5]).shape == (7, 5, 2)
