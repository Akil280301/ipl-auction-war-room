.PHONY: app test lint pipeline stats
app:      ; streamlit run app.py
test:     ; python -m pytest -q tests
lint:     ; ruff check . --select E9,F63,F7,F82
pipeline: ; python pipeline.py
stats:    ; python scripts/build_stats.py --comps smat ipl t20i && python pipeline.py
