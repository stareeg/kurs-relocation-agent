# Аудит датасетов (gpt-4.1-mini)

Проверка моделью уже собранных датасетов: где вопросы плохие. Датасеты не меняются.

## DS4 — 60 вопросов

verdict: {'ok': 58, 'ambiguous': 2}; эталон подтверждён источником: 60/60.

- ds4-0011 [ambiguous] На какой максимальный общий срок выдается временный вид на жительство в Грузии? — The source states that the maximum total period for a temporary Georgian residence permit is six years (Article 14, paragraph 1). It also mentions that a first permit can be issued for up to one year and extended up to five years, totaling six years. Additionally, in special cases, a first permit may be issued for five years (paragraph 4). Thus, 'not more than six years' is correct, but 'not more than five years' can also be considered correct in special cases, making the answer ambiguous between options 0 and 4.
- ds4-0039 [ambiguous] В какие сроки в Грузии исполняется судебное решение о признании забастовки незаконной? — The source states that the court decision declaring a strike illegal shall be executed 'without delay,' which matches the gold answer (option 1). Option 4 ('within 24 hours from announcement') is a specific interpretation of 'without delay' and can be considered consistent with the source's intent. Other options specify fixed timeframes not supported by the source. Therefore, both options 1 and 4 are correct, making the verdict ambiguous.

## DS5 — 31 вопросов

verdict: {'ok': 29, 'one_document': 2}; нужны оба фрагмента: 29/31; эталон подтверждён: 31/31

- ds5-0005 [one_document] В законодательстве какой из двух стран (Казахстан или Узбекистан) прямо установлена обязанность получателей выплат по потере кормильца извещать об обстоятельствах, меняющих их размер, в течение десяти рабочих дней? — Фрагмент A (Казахстан) прямо устанавливает обязанность получателей выплат по потере кормильца информировать об обстоятельствах, меняющих размер выплат, в течение десяти рабочих дней. Фрагмент B (Узбекистан) не содержит такой нормы. Для ответа достаточно одного фрагмента — A.
- ds5-0021 [one_document] В Налоговом кодексе какой из стран (Армении или Узбекистана) закреплен закрытый перечень обязательных элементов, при наличии которых налог считается установленным? — Фрагмент A (Армения) содержит чёткий закрытый перечень обязательных элементов, при наличии которых налог считается установленным, тогда как Фрагмент B (Узбекистан) не содержит такой информации. Следовательно, эталон, указывающий на Армению, подтверждается одним фрагментом.

## DS2 — 33 запросов dev, которых не нашёл ни один поиск

verdict: {'ok': 32, 'lost_key': 1}. Остальные «промахи» поиска — верные запросы, просто трудные.

- ds2-0311-pa [lost_key] «Необходим ли приказ о проведении надзорных мероприятий за возвратом денежных средств в Республике Казахстан?» ← «Требуется ли оформление акта о назначении проверки валютного контроля по репатриации валюты в Казахстане?» — Исходный вопрос касается оформления акта о назначении проверки валютного контроля по репатриации валюты, тогда как поисковый запрос говорит о необходимости приказа о проведении надзорных мероприятий за возвратом денежных средств. Запрос потерял ключевую сущность — оформление акта и конкретно валютный контроль по репатриации валюты в Казахстане.
