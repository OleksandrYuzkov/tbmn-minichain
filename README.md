# minichain: власний блокчейн з нуля

Практичне заняття № 1 з дисципліни «Технологія блокчейн та машинне навчання», ХНУРЕ, 2026.
Автор: Юзков О. М., ПЗПІ-23-4.

Навчальна криптовалюта на Python: гаманці (ECDSA secp256k1), підписані транзакції, мемпул із чотирма перевірками,
дерево Меркла, Proof of Work з автоматичним коригуванням складності, мережа вузлів по HTTP з вибором
ланцюга з найбільшою сумарною роботою. Сторонні бібліотеки лише допоміжні: `cryptography` (підписи),
стандартний `http.server`, `pytest`, `matplotlib`.

## Запуск трьох вузлів

```
pip install -r requirements-dev.txt
python scripts/run_nodes.py --fresh
```

Вузли слухають `http://127.0.0.1:5001`, `5002`, `5003`. Оглядач блоків: відкрити адресу будь-якого вузла в браузері.
Збережені ланцюги лежать у `data/chain_<порт>.json` і підхоплюються після перезапуску (без `--fresh`).

П'ять вузлів у Docker:

```
docker compose up --build
```

(порти 6001–6005 на localhost).

## Команди (CLI)

```
python -m minichain.cli wallet alice                 # створити гаманець (ключ у wallets/, не в git)
python -m minichain.cli mine alice                   # намайнити блок, винагорода alice
python -m minichain.cli send alice bob 20 --fee 2    # надіслати транзакцію
python -m minichain.cli chain --full                 # показати ланцюг
python -m minichain.cli balance bob                  # баланс адреси або імені гаманця
python -m minichain.cli validate                     # повна перевірка ланцюга
python -m minichain.cli peer http://127.0.0.1:5004   # додати сусіда
python -m minichain.cli sync                         # синхронізуватися з мережею
python -m minichain.cli network off|on               # відключити вузол від мережі (для розгалуження)
python -m minichain.cli --node http://127.0.0.1:5002 status
```

REST API: `GET /status /chain /headers /mempool /balance/<addr> /validate /proof/<txid> /peers /peers/status /log`,
`POST /tx /mine /block /peers /sync /network`.

## Тести, атаки, експерименти

```
python -m pytest -q                       # 41 тест
python scripts/attacks.py                 # п'ять атак і реакція системи
python scripts/experiment.py              # час майнінгу від складності -> results/mining.png
python scripts/attack51.py                # атака 51 %: симуляція і живий приклад -> results/attack51.png
python scripts/demo_network.py            # сценарій синхронізації та розгалуження (вузли мають бути запущені)
```

На Windows перед скриптами: `$env:PYTHONPATH="."`.

## Структура

| Модуль | Призначення |
|---|---|
| `minichain/crypto.py` | ключі, адреса = SHA-256(публічний ключ)[:20], підпис, детермінована серіалізація |
| `minichain/tx.py` | транзакція, txid, винагорода майнеру |
| `minichain/merkle.py` | корінь Меркла, доказ включення |
| `minichain/block.py` | заголовок, хеш, Proof of Work |
| `minichain/chain.py` | генезис, стан, повна перевірка, складність, файл |
| `minichain/mempool.py` | черга, чотири перевірки, відбір за комісією |
| `minichain/node.py` | вузол, REST API, розгалуження |
| `minichain/light.py` | легкий клієнт (лише заголовки + доказ Меркла) |
| `minichain/cli.py` | консольне керування |
| `minichain/explorer.html` | оглядач блоків |
