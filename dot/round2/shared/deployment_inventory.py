"""Read test host deployment receipts and historical timing without loading Qwen weights."""
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path.home()/".local/share/qwen4-bf16-eval"
ENGINE = ROOT/"engine-hip/llama-server"
RECIPES = {
    "IQ4_XS":"iq4-xs-capability-gpu-vision-mtp1",
    "Q4_K_XL":"q4-xl-cache-mib-1024-capability-cpu-experts-10-gpu-vision-mtp1-resident-load",
    "Q5_K_XL":"q5-xl-cache-mib-768-capability-cpu-experts-14-gpu-vision-mtp1-resident-load",
    "Q6_K_XL":"q6-xl-cache-mib-1024-capability-cpu-experts-17-gpu-vision-mtp1-resident-load",
}


def main():
    timings = {}
    weights = {}
    for quant in ["IQ3_XXS",*RECIPES]:
        folder = ROOT if quant=="IQ4_XS" else ROOT/f"UD-{quant}"
        marker = ROOT/"iq4-xs-weights-verified.txt" if quant=="IQ4_XS" else folder/"verified.txt"
        shards = sorted(folder.glob(f"Qwen4-35B-A3B-UD-{quant}-*.gguf"))
        if len(shards)!=2:
            raise ValueError(f"{quant}: incomplete weights")
        weights[quant] = {"files":[{"path":str(s),"bytes":s.stat().st_size,"gguf_header":s.open("rb").read(4).decode()}
                                   for s in shards],"receipt":marker.read_text().strip() if marker.is_file() else None}
        if quant not in RECIPES:
            continue
        timings[quant] = {}
        for case in ("data","reasoning","coding","text"):
            path = ROOT/RECIPES[quant]/f"{case}.summary.json"
            if path.exists():
                stats=json.loads(path.read_text())
                scalar = {k:v for k,v in stats.items() if isinstance(v,(int,float,bool))
                          and any(word in k.lower() for word in ("seconds","wall","time","rate","vram","token","speed","duration"))}
                timings[quant][case]=scalar
    low = ROOT / "pi-v31-compare.lAWmEb/v77low-iq3xxs-mixed"
    timings["IQ3_XXS"] = {"history_artifacts": sorted(p.name for p in low.iterdir() if p.is_file())}
    with ENGINE.open("rb") as file:
        sha=hashlib.file_digest(file,"sha256").hexdigest()
    version = subprocess.run([str(ENGINE),"--version"],capture_output=True,check=True,text=True)
    print(json.dumps({"engine_build":(version.stdout+version.stderr).strip(),
                     "engine_sha256":sha,"weights":weights,"historical_timings":timings},indent=2))


if __name__ == "__main__":
    main()
