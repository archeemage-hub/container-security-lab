# Утверждения рукописи и проверочные материалы

| Утверждение | Файл и поля | Граница вывода |
|---|---|---|
| Исходный набор выполнен до и после опытов | validation-before-research/checks.json и checks.json: passed=total=41 | Функциональные проверки, не доля защищённости |
| Итоговая серия содержит 65 пар | research/results.json: pairs, metadata.repeats=5, summary | 13 условий; один локальный узел |
| Дополнительные контроли: 15 not_confirmed, 10 inconclusive | controls/results.json, experiments/CONTROL_PROTOCOL.md | Пять специально заданных условий, отдельно от основных 65 |
| На контрольных парах три правила дают 10, 5 и 0 ошибочных подтверждений | `python3 scripts/check_evidence.py --compare-control-rules`, `rule_comparison.*.pair_ids` указывает записи в controls/results.json | 25 контрольных пар, без оценки доли ошибок на других стендах |
| Восемь несогласованностей выявлены новой версией и пропущены прежней | auditor-comparison.json, auditor-regression.log, auditor-baseline | Конечный набор регрессионных случаев, не универсальный детектор подмены |
| Пройдены 24 программных теста | unit-tests.log, tests/ | Проверка правил и ожидания, отдельно от опытов Docker/Kubernetes |
| Устойчивость готовности после DNS-сбоев | deployment-readiness.json, archive/preliminary-runs | Проверка GET; не гарантия доступности на любой инфраструктуре |
| Пилот: 55 confirmed и 10 inconclusive | research-pilot/results.json; PROTOCOL-v1.md; research-v1.py.txt | Пилот не объединён с итоговыми наблюдениями |
| UID и read-only rootfs ограничивают запись по отдельности | docker_non_root, docker_read_only_rootfs: reference/controlled, errno 13/30 | Путь /etc в диагностическом контейнере |
| Capabilities ограничивают создание raw socket | docker_drop_capabilities: allowed true/false, errno 1 | Пакеты не отправлялись |
| no-new-privileges сохраняет euid 10001 | docker_no_new_privileges: ruid/euid | Только диагностический setuid helper |
| Seccomp возвращает EPERM для getpgid(0) | docker_seccomp_custom: details/errno | Пользовательский профиль; не оценка RuntimeDefault |
| Restricted отвергает шесть отдельных изменений | admission_*: manifest, stderr и valid_manifest_positive_control | Серверный dry-run; Pod не запущены |
| Сетевые ограничения обратимы при работоспособном приложении | network_policy_set: samples и application_controls | Набор шести политик, не вклад каждого правила |
| В итоговом сетевом условии 15 Connection refused | controlled.samples[*].kind в пяти network_policy_set | Это конкретный вид ошибки, не тайм-аут |
| list Secrets меняется при изменении роли | rbac_secret_list и pod_list_positive_control | SubjectAccessReview через impersonation; содержимое не читалось |
| Secret зашифрован в SQLite/Kine | checks.json: check 40; encryption-status.txt | Конкретная запись и маркер AES-CBC, не аудит криптографии |
| Среда нового запуска | environment.json и research/results.json.metadata | UTC; ядро 7.0.0-38-generic, Docker 29.4.1, K3s 1.37.1+k3s1 |

scripts/check_evidence.py повторно вычисляет исходы и проверяет комплектность всех
пар и хеши протокола/сценария. MANIFEST.sha256 контролирует целостность комплекта.
Автоматическая проверка не заменяет прочтение и утверждение данных авторами.

Последняя серия записана 09.11.2026 по UTC, что соответствует 10.11.2026 по Москве.
Предварительные запуски не объединяются с итоговыми. Сбой внешнего процесса
и возобновление завершающей проверки описаны в execution-note.json.
