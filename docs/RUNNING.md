# Run from source

1. Download the [current Source_Code.zip](https://cafq.netlify.app/Source_Code.zip).
2. Extract that archive. It contains the complete app, including the `web` and `drizzle` folders. The Python files shown separately in the repository are also available for reading.
3. Install Python 3.10 or later. Open a terminal in the extracted folder.

## Windows

```powershell
py -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe app.py
```

## Linux / macOS

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python app.py
```

4. Open http://127.0.0.1:5000 in your browser.
5. On the first run, the terminal prints a local supervisor password. Keep it private. This password is separate from the online app.

Press **Ctrl+C** in the terminal to stop the local server. The queue is saved in `cafeteria.sqlite3` in the extracted folder.

For the small terminal demonstration, run `python queue_engine.py`.
