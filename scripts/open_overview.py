"""Open the local dashboard once Streamlit is ready, without a first-run prompt."""
from time import sleep
from urllib.request import urlopen
from webbrowser import open_new_tab

URL = "http://127.0.0.1:8504"

if __name__ == "__main__":
    for _ in range(60):
        try:
            with urlopen(URL + "/_stcore/health", timeout=1) as response:
                if response.read().strip() == b"ok":
                    open_new_tab(URL)
                    break
        except OSError:
            pass
        sleep(0.5)
