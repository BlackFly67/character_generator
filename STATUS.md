Updated: 2026-12-24 15:44 MSK
Turn: 15
Done: Исправлены иконка глитча и превью в EXE: возвращён PIL.ImageStat (нужен ImageEnhance для FX-иконок) и добавлен --hidden-import secrets (нужен numpy.random.RandomState в glitch). EXE 6.2.2 пересобран (onefile + UPX): 16 880 261 байт (16,10 МиБ; было 20 432 325), авторство BlackFly67 в свойствах. В архиве подтверждены secrets, PIL.ImageStat, PIL.ImageEnhance; debug-сборка с glitch_enabled=true отработала 9 с без ошибок в stderr; 10 тестов проходят.
Active files: tools/build_exe.py, dist/CharacterGenerator-6.2.2.exe, STATUS.md
Open issues: Поддерживаются только PNG/BMP/GIF/JPEG/WebP; при добавлении форматов обновить список исключений Pillow. Локальный config.json имеет локальные правки (glitch_enabled=true, text_font_size=382) после запусков — не откатывался.
Next step: Передать EXE пользователю; при необходимости собрать ещё компактнее за счёт отказа от numpy.random или неиспользуемых Tcl-кодировок.
