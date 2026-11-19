.PHONY: check
check:
	python3 tools/check_project.py
	python3 -m compileall -q controller lab evaluation tools
