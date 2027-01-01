"""Optional independent cross-check. Run with Python and scikit-learn >= 1.3."""

import json
from pathlib import Path
import subprocess

import numpy as np
from sklearn.metrics import confusion_matrix, precision_recall_fscore_support


def main():
    program = """
import {metrics} from './evaluation.mjs';
let cases=[];
for(let tp=0;tp<=6;tp++)for(let tn=0;tn<=7;tn++)
for(let fp=0;fp<=7-tn;fp++)for(let fn=0;fn<=6-tp;fn++){
 const counts=[tp,tn,fp,fn];
 const data=counts.flatMap((n,i)=>Array.from({length:n},
   ()=>[0,0,0,[true,false,false,true][i],[true,false,true,false][i]]));
 if(data.length)cases.push([counts,metrics(data)]);
}
console.log(JSON.stringify(cases))
"""
    cases = json.loads(subprocess.check_output(
        ["node", "--input-type=module", "-e", program], cwd=Path(__file__).parent))
    assert len(cases) == 1007
    for (tp, tn, fp, fn), score in cases:
        real = [1]*tp + [0]*tn + [0]*fp + [1]*fn
        predicted = [1]*tp + [0]*tn + [1]*fp + [0]*fn
        actual = [score[k] for k in ("tn", "fp", "fn", "tp")]
        np.testing.assert_array_equal(
            confusion_matrix(real, predicted, labels=[0, 1]).ravel(), actual)
        p, r, f, _ = precision_recall_fscore_support(
            real, predicted, average="binary", zero_division=np.nan)
        fpr = fp/(tn+fp) if tn+fp else np.nan
        for key, reference in zip(("precision", "recall", "f1", "fpr"), (p, r, f, fpr)):
            if np.isnan(reference):
                assert score[key] is None
            else:
                np.testing.assert_allclose(score[key], reference, rtol=0, atol=1e-12)
    print(f"Verified {len(cases)} nonempty confusion matrices")


if __name__ == "__main__":
    main()
