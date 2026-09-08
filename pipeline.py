from __future__ import annotations
from datetime import datetime
from pathlib import Path
import json

from collector import collect_live, collect_sample
from ranking import cluster_and_rank
from writer import write_copy
from renderer import render_set
from config import TOP_N

BASE=Path(__file__).parent
OUT=BASE/"outputs"

def run_pipeline(mode="live", top_n=None):
    top_n = top_n or TOP_N

    if mode=="sample":
        items=collect_sample()
        warnings=[]
        used="sample"
    else:
        items,warnings=collect_live(max_retries=2)
        if len(items)<5:
            items=collect_sample()
            warnings.append("라이브 수집량이 너무 적어 샘플 데이터로 자동 우회했습니다.")
            used="sample-fallback"
        else:
            used="live"

    ranked=cluster_and_rank(items)
    stamp=datetime.now().strftime("%Y%m%d_%H%M%S")
    run_dir=OUT/stamp
    run_dir.mkdir(parents=True,exist_ok=True)

    results=[]
    for rank,cl in enumerate(ranked[:top_n],1):
        copy=write_copy(cl)
        d=run_dir/f"{rank:02d}_{cl.cluster_id}"
        imgs=render_set(copy,cl,d)
        item={"rank":rank,"cluster":cl.to_dict(),"copy":copy,"images":imgs,"status":"draft"}
        (d/"content.json").write_text(json.dumps(item,ensure_ascii=False,indent=2),encoding="utf-8")
        results.append(item)

    manifest={
        "created_at":datetime.now().isoformat(),
        "mode":used,
        "item_count":len(items),
        "cluster_count":len(ranked),
        "warnings":warnings,
        "results":results,
    }
    (run_dir/"manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding="utf-8")
    (OUT/"latest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding="utf-8")
    return manifest
