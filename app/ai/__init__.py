"""ИИ MyDoc: ядро перенесено из Angime (`backend/app/ai`) и переделано под запись к врачу.

Поток: `agent.BookingAgent` (цикл модели и tools) → `tools.ToolRunner` (данные только из
API MyDoc) → `guardrails.check_reply` (каждое время, цена и «запись создана» — по фактам
хода). Медицинских решений ИИ не принимает.
"""
