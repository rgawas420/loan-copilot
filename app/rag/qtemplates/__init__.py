"""Editable customer input templates from 9PAISA.pdf (CUSTOMER_TEMPLATES_PROMPT.md, CUSTOMER_TEMPLATES_AUDIT.md).

conditions.py  show / hide conditions as data, and their evaluator
seed.py        version 1 of every template and the question library (the PDF as data)
derive.py      values worked out in code for the engine (turnover, hl_purpose, veh_cost ...)
walk.py        which questions apply, the next one, what is missing
keymap.py      saved chats from the old questionnaire: old answers carried to the template keys

Storage, versions and the QUESTION_TEMPLATES switch: app/services/question_templates.py.
"""
