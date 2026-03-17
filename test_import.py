import traceback
try:
    from fastapi import FastAPI
    print("FastAPI import OK")
except Exception as e:
    traceback.print_exc()
