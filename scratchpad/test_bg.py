import time, os, sys
print("PYTHONPATH=", os.environ.get("PYTHONPATH"), flush=True)
print("sys.path0=", sys.path[0], flush=True)
time.sleep(5)
print("done", flush=True)
