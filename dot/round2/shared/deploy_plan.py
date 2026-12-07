"""Print the candidate remote launch command without running or stopping any service."""
import argparse
from pathlib import Path
import shlex

PROFILES = {
    "unsloth_iq4xs": ("IQ4_XS",None,None),
    "unsloth_q4kxl": ("Q4_K_XL",10,1024),
    "unsloth_q5kxl": ("Q5_K_XL",14,768),
    "unsloth_q6kxl": ("Q6_K_XL",17,1024),
}



def command(profile, home):
    qwen = home/".local/share/qwen4-bf16-eval"
    if profile in PROFILES:
        quant, experts, cache = PROFILES[profile]
        prefix = qwen if experts is None else qwen/f"UD-{quant}"
        weight = prefix/f"Qwen4-35B-A3B-UD-{quant}-00001-of-00002.gguf"
        model = "qwen4-35b-a3b-unsloth-ud-" + ("iq4-xs" if experts is None else quant.lower())
        placement = [] if experts is None else ["--n-cpu-moe",str(experts),"--moe-cache-mib",str(cache)]
        return [
            str(qwen/"engine-hip/llama-server"),"--model",str(weight),"--mmproj",str(qwen/"mmproj-BF16.gguf"),
            "--mmproj-offload","--host","127.0.0.1","--port","18415","--alias",model,"--api-key","local-eval",
            "--ctx-size","65536","--parallel","1","--n-predict","16384","--jinja",
            "--load-mode","mmap" if experts is None else "none","--lazy-mode","on",
            "-ot","per_layer_token_embd=CPU",*placement,"--n-gpu-layers","auto","--fit","on","--fit-target","4096",
            "--batch-size","512","--ubatch-size","128","--threads","24","--reasoning","on",
            "--reasoning-format","deepseek","--reasoning-budget","12288","--no-warmup",
            "--spec-type","draft-mtp","--spec-draft-n-max","1","--fit-ctx","65536",
        ]
    if profile=="unsloth_iq3xxs":
        weight = qwen/"UD-IQ3_XXS/Qwen4-35B-A3B-UD-IQ3_XXS-00001-of-00002.gguf"
        return [
            str(qwen/"engine-hip/llama-server"),"--model",str(weight),"--host","127.0.0.1",
            "--port","18415","--alias","qwen4-35b-a3b-unsloth-ud-iq3_xxs","--api-key","local-eval",
            "--ctx-size","65536","--parallel","1","--jinja","--load-mode","none","--lazy-mode","off",
            "-ot","per_layer_token_embd=CPU","--n-gpu-layers","40","--fit","off",
            "--cache-type-k","q8_0","--cache-type-v","q8_0","--threads","24",
            "--reasoning","on","--reasoning-format","deepseek","--reasoning-budget","12288",
            "--n-predict","16384","--temp","0","--no-warmup","--n-cpu-moe","24",
            "--moe-cache-mib","1536","--cache-ram","8192","--spec-type","none",
            "--mmproj",str(qwen/"mmproj-BF16.gguf"),"--mmproj-offload",
        ]
    poly = home/".local/share/poly-eval"
    terminal = poly/"src/terminal"
    return ["cd",str(terminal),"&&",str(terminal/".venv/bin/python"),"serve/server.py","--engine","strata",
            "--config",str(poly/"poly-final.json"),"--host","127.0.0.1","--port","18497"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile",choices=[*PROFILES,"unsloth_iq3xxs","qwen4"])
    parser.add_argument("--home",type=Path,default=Path("/home/user"))
    args = parser.parse_args()
    words = command(args.profile,args.home)
    if args.profile=="qwen4":
        print(shlex.join(words[:2]),"&&",shlex.join(words[3:]))
    else:
        print(shlex.join(words))


if __name__ == "__main__":
    main()
