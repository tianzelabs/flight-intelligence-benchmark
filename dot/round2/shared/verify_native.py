"""Open all four native notebook routes and stop the temporary local UI processes."""
import json
from pathlib import Path
import signal
import subprocess
import sys
import time
from urllib.request import urlopen

from engine import PRODUCTS, ROOT
from ui import seed


def main():
    outcomes = {}
    for product, (folder, filename, port, title) in PRODUCTS.items():
        ident = seed(product,refresh=True)
        route = f"http://127.0.0.1:{port}/notebooks/{title.lower().replace(' ','-')}-{ident}"
        with (ROOT/f"evidence/native-{product}.log").open("w") as log:
            process = subprocess.Popen([sys.executable,str(ROOT/"shared/ui.py"),product],
                                       stdout=log,stderr=subprocess.STDOUT)
            try:
                for _ in range(50):
                    if process.poll() is not None:
                        raise ValueError(f"{product} quit before binding the local notebook")
                    try:
                        with urlopen(route,timeout=2) as page:
                            body = page.read()
                            outcomes[product] = {"url":route,"http_status":page.status,"bytes":len(body),
                                                 "local_database":str(Path(folder)/filename)}
                            break
                    except OSError:
                        time.sleep(0.2)
                else:
                    raise TimeoutError(f"{product} notebook did not open")
            finally:
                if process.poll() is None:
                    process.send_signal(signal.SIGINT)
                    try:
                        process.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        process.terminate()
                        process.wait(timeout=5)
    (ROOT/"evidence/native-notebooks.json").write_text(json.dumps(outcomes,indent=2)+"\n")


if __name__ == "__main__":
    main()
