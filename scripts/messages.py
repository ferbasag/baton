"""The messages the user sees from baton's hooks, in every language baton speaks.

Only text that reaches the user without Claude in between lives here: the notes from the hooks
(listed under Keys below) and the start sentence the user may paste into another window.
Everything Claude writes (handovers, replies, questions) comes in the user's language anyway,
so the skill and the reminders for Claude stay in English (German too, for historical reasons).

English and German are written by hand. The other languages are machine translations: a
correction from a native speaker is welcome. Every language must have the same keys and the
same {placeholders} as English (tests/test_messages.py checks it).

Keys: sentence (the start sentence, {path}), taking (after /clear, {path}), expired (mark too
old, {hours} and {sentence}), unavailable (marked handover gone or no longer open, {path}), guess (context
window size not known yet), broken (a Claude Code update broke a self-check, {version} and {checks}).
"""

# Language codes as baton accepts them in ~/.baton/config.json, with their own names.
NAMES = {
    "en": "English",
    "cs": "Čeština",
    "de": "Deutsch",
    "es": "Español",
    "fr": "Français",
    "hu": "Magyar",
    "it": "Italiano",
    "ja": "日本語",
    "ko": "한국어",
    "nl": "Nederlands",
    "pl": "Polski",
    "pt-BR": "Português (Brasil)",
    "ru": "Русский",
    "tr": "Türkçe",
    "uk": "Українська",
    "zh-Hans": "简体中文",
    "zh-Hant": "繁體中文",
}

MESSAGES = {
    "en": {
        "sentence": "Read {path} and continue there.",
        "taking": "🤝 baton: handover ready. To pick it up here, send any message, even just a dot. ({path})",
        "expired": "🤝 baton: the handover mark of this window was older than {hours} hours and was dropped. "
                   "To continue anyway, send: {sentence}",
        "unavailable": "🤝 baton: the handover marked in this window is gone or no longer open, perhaps another chat took it. This chat starts empty. ({path})",
        "guess": "🤝 baton: the size of your context window is not known yet, so the reminders assume 200,000 tokens. baton learns the real size at the first automatic compaction, or you set `window` in ~/.baton/config.json.",
        "broken": "🤝 baton: Claude Code {version} changed something baton relies on ({checks}). baton may stay silent where it should help. For details, type `/baton doctor`.",
    },
    "cs": {
        "sentence": "Přečti si {path} a pokračuj tam.",
        "taking": "🤝 baton: předání je připravené. Pošli jakoukoli zprávu, stačí tečka, a tento chat ho převezme. ({path})",
        "expired": "🤝 baton: značka předání v tomto okně byla starší než {hours} hodin a byla zrušena. "
                   "Chceš-li přesto pokračovat, pošli: {sentence}",
        "unavailable": "🤝 baton: předání označené v tomto okně už neexistuje nebo už není otevřené, možná ho převzal jiný chat. Tento chat začíná prázdný. ({path})",
        "guess": "🤝 baton: velikost tvého kontextového okna zatím není známá, proto připomínky počítají s 200 000 tokeny. baton zjistí skutečnou velikost při prvním automatickém shrnutí, nebo nastav `window` v ~/.baton/config.json.",
        "broken": "🤝 baton: Claude Code {version} změnil něco, na co baton spoléhá ({checks}). baton může mlčet tam, kde má pomoci. Podrobnosti: napiš `/baton doctor`.",
    },
    "de": {
        "sentence": "Lies {path} und mach dort weiter.",
        "taking": "🤝 baton: Übergabe bereit. Schick irgendeine Nachricht, ein Punkt reicht, dann übernimmt dieser Chat sie. ({path})",
        "expired": "🤝 baton: Die Übergabe-Marke dieses Fensters war älter als {hours} Stunden und ist "
                   "verfallen. Weiter geht es mit: {sentence}",
        "unavailable": "🤝 baton: Die in diesem Fenster markierte Übergabe ist weg oder nicht mehr offen, vielleicht hat ein anderer Chat sie übernommen. Dieser Chat beginnt leer. ({path})",
        "guess": "🤝 baton: Die Größe deines Kontextfensters ist noch unbekannt, darum rechnen die Erinnerungen mit 200.000 Token. baton lernt die echte Größe bei der ersten automatischen Zusammenfassung, oder du trägst `window` in ~/.baton/config.json ein.",
        "broken": "🤝 baton: Claude Code {version} hat etwas geändert, worauf baton baut ({checks}). baton schweigt dann womöglich, wo es helfen soll. Einzelheiten: `/baton doctor` tippen.",
    },
    "es": {
        "sentence": "Lee {path} y continúa desde ahí.",
        "taking": "🤝 baton: traspaso listo. Envía cualquier mensaje, basta un punto, y este chat lo retoma. ({path})",
        "expired": "🤝 baton: la marca de traspaso de esta ventana tenía más de {hours} horas y se descartó. "
                   "Para continuar de todos modos, envía: {sentence}",
        "unavailable": "🤝 baton: el traspaso marcado en esta ventana ya no existe o ya no está abierto, quizá otro chat lo tomó. Este chat empieza vacío. ({path})",
        "guess": "🤝 baton: aún no se conoce el tamaño de tu ventana de contexto, así que los recordatorios suponen 200.000 tokens. baton aprende el tamaño real en la primera compactación automática, o puedes poner `window` en ~/.baton/config.json.",
        "broken": "🤝 baton: Claude Code {version} cambió algo de lo que depende baton ({checks}). baton puede quedarse callado donde debería ayudar. Para más detalles, escribe `/baton doctor`.",
    },
    "fr": {
        "sentence": "Lis {path} et continue à partir de là.",
        "taking": "🤝 baton : passation prête. Envoie n'importe quel message, un point suffit, et ce chat la reprend. ({path})",
        "expired": "🤝 baton : la marque de passation de cette fenêtre datait de plus de {hours} heures et a été "
                   "supprimée. Pour continuer quand même, envoie : {sentence}",
        "unavailable": "🤝 baton : la passation marquée dans cette fenêtre n'existe plus ou n'est plus ouverte, peut-être qu'un autre chat l'a reprise. Ce chat commence vide. ({path})",
        "guess": "🤝 baton : la taille de ta fenêtre de contexte n'est pas encore connue, les rappels supposent donc 200 000 tokens. baton apprend la vraie taille à la première compaction automatique, ou tu peux régler `window` dans ~/.baton/config.json.",
        "broken": "🤝 baton : Claude Code {version} a changé quelque chose dont baton dépend ({checks}). baton risque de se taire là où il devrait aider. Pour les détails, tape `/baton doctor`.",
    },
    "hu": {
        "sentence": "Olvasd el ezt: {path}, és folytasd ott.",
        "taking": "🤝 baton: az átadás kész. Küldj bármilyen üzenetet, egy pont is elég, és ez a chat átveszi. ({path})",
        "expired": "🤝 baton: az ablak átadásjelölése {hours} óránál régebbi volt, ezért törlődött. "
                   "Ha mégis folytatnád, küldd el: {sentence}",
        "unavailable": "🤝 baton: az ebben az ablakban megjelölt átadás már nincs meg, vagy már nem nyitott, talán egy másik chat vette át. Ez a chat üresen indul. ({path})",
        "guess": "🤝 baton: a kontextusablakod mérete még nem ismert, ezért az emlékeztetők 200 000 tokennel számolnak. A baton az első automatikus tömörítéskor megtanulja a valódi méretet, vagy add meg a `window` értéket a ~/.baton/config.json fájlban.",
        "broken": "🤝 baton: a Claude Code {version} megváltoztatott valamit, amire a baton épít ({checks}). A baton ezért hallgathat ott, ahol segítenie kellene. Részletek: írd be: `/baton doctor`.",
    },
    "it": {
        "sentence": "Leggi {path} e continua da lì.",
        "taking": "🤝 baton: passaggio di consegne pronto. Invia un messaggio qualsiasi, basta un punto, e questa chat lo riprende. ({path})",
        "expired": "🤝 baton: il segno di passaggio di consegne di questa finestra aveva più di {hours} ore ed è "
                   "stato scartato. Per continuare comunque, invia: {sentence}",
        "unavailable": "🤝 baton: il passaggio di consegne segnato in questa finestra non c'è più o non è più aperto, forse un'altra chat l'ha preso. Questa chat parte vuota. ({path})",
        "guess": "🤝 baton: la dimensione della tua finestra di contesto non è ancora nota, quindi i promemoria assumono 200.000 token. baton impara la dimensione reale alla prima compattazione automatica, oppure imposta `window` in ~/.baton/config.json.",
        "broken": "🤝 baton: Claude Code {version} ha cambiato qualcosa su cui baton si basa ({checks}). baton potrebbe restare in silenzio dove dovrebbe aiutare. Per i dettagli, scrivi `/baton doctor`.",
    },
    "ja": {
        "sentence": "{path} を読んで、そこから続けてください。",
        "taking": "🤝 baton: 引き継ぎの準備ができました。何かメッセージを送ってください（句点ひとつで十分です）。このチャットが引き継ぎます。({path})",
        "expired": "🤝 baton: このウィンドウの引き継ぎマークは {hours} 時間以上前のものだったため、破棄されました。"
                   "それでも続ける場合は、次を送ってください: {sentence}",
        "unavailable": "🤝 baton：このウィンドウで印を付けた引き継ぎは、もう無いか、すでに開いていません。別のチャットが引き取った可能性があります。このチャットは空の状態で始まります。({path})",
        "guess": "🤝 baton: コンテキストウィンドウの大きさがまだ分からないため、リマインダーは 200,000 トークンを前提にしています。baton は最初の自動圧縮で実際の大きさを学びます。今すぐ設定するには ~/.baton/config.json に `window` を書いてください。",
        "broken": "🤝 baton: Claude Code {version} で、baton が頼りにしている部分が変わりました（{checks}）。baton が本来手伝う場面で黙ってしまう可能性があります。詳しくは `/baton doctor` と入力してください。",
    },
    "ko": {
        "sentence": "{path} 파일을 읽고 거기서부터 이어서 진행해 주세요.",
        "taking": "🤝 baton: 인수인계가 준비되었습니다. 아무 메시지나 보내세요. 마침표 하나면 충분하며, 이 채팅이 이어받습니다. ({path})",
        "expired": "🤝 baton: 이 창의 인수인계 표시가 {hours}시간보다 오래되어 삭제되었습니다. "
                   "그래도 계속하려면 다음을 보내세요: {sentence}",
        "unavailable": "🤝 baton: 이 창에서 표시한 인수인계가 없어졌거나 더 이상 열려 있지 않습니다. 다른 채팅이 가져갔을 수 있습니다. 이 채팅은 빈 상태로 시작합니다. ({path})",
        "guess": "🤝 baton: 컨텍스트 창의 크기를 아직 모르기 때문에 알림은 200,000 토큰을 기준으로 합니다. baton은 첫 자동 압축 때 실제 크기를 배웁니다. 지금 설정하려면 ~/.baton/config.json 에 `window` 를 넣으세요.",
        "broken": "🤝 baton: Claude Code {version} 에서 baton 이 의존하는 부분이 바뀌었습니다({checks}). baton 이 도와야 할 때 조용할 수 있습니다. 자세한 내용은 `/baton doctor` 를 입력하세요.",
    },
    "nl": {
        "sentence": "Lees {path} en ga daar verder.",
        "taking": "🤝 baton: overdracht klaar. Stuur een willekeurig bericht, een punt is genoeg, en deze chat neemt het over. ({path})",
        "expired": "🤝 baton: de overdrachtsmarkering van dit venster was ouder dan {hours} uur en is verwijderd. "
                   "Wil je toch verdergaan, stuur dan: {sentence}",
        "unavailable": "🤝 baton: de overdracht die in dit venster gemarkeerd was, is weg of niet meer open, misschien heeft een andere chat hem overgenomen. Deze chat begint leeg. ({path})",
        "guess": "🤝 baton: de grootte van je contextvenster is nog niet bekend, dus de herinneringen gaan uit van 200.000 tokens. baton leert de echte grootte bij de eerste automatische samenvatting, of je zet `window` in ~/.baton/config.json.",
        "broken": "🤝 baton: Claude Code {version} heeft iets veranderd waar baton op steunt ({checks}). baton kan daardoor stil blijven waar het zou moeten helpen. Typ `/baton doctor` voor details.",
    },
    "pl": {
        "sentence": "Przeczytaj {path} i kontynuuj od tego miejsca.",
        "taking": "🤝 baton: przekazanie gotowe. Wyślij dowolną wiadomość, wystarczy kropka, a ten czat je przejmie. ({path})",
        "expired": "🤝 baton: znacznik przekazania w tym oknie był starszy niż {hours} godzin i został usunięty. "
                   "Aby mimo to kontynuować, wyślij: {sentence}",
        "unavailable": "🤝 baton: przekazanie oznaczone w tym oknie zniknęło albo nie jest już otwarte, może przejął je inny czat. Ten czat zaczyna się pusty. ({path})",
        "guess": "🤝 baton: rozmiar twojego okna kontekstu nie jest jeszcze znany, więc przypomnienia zakładają 200 000 tokenów. baton pozna prawdziwy rozmiar przy pierwszej automatycznej kompresji, albo ustaw `window` w ~/.baton/config.json.",
        "broken": "🤝 baton: Claude Code {version} zmienił coś, na czym opiera się baton ({checks}). baton może milczeć tam, gdzie powinien pomóc. Szczegóły: wpisz `/baton doctor`.",
    },
    "pt-BR": {
        "sentence": "Leia {path} e continue a partir daí.",
        "taking": "🤝 baton: passagem de bastão pronta. Envie qualquer mensagem, um ponto basta, e este chat assume. ({path})",
        "expired": "🤝 baton: a marca de passagem de bastão desta janela tinha mais de {hours} horas e foi "
                   "descartada. Para continuar mesmo assim, envie: {sentence}",
        "unavailable": "🤝 baton: a passagem de bastão marcada nesta janela sumiu ou não está mais aberta, talvez outro chat a tenha assumido. Este chat começa vazio. ({path})",
        "guess": "🤝 baton: o tamanho da sua janela de contexto ainda não é conhecido, então os lembretes supõem 200.000 tokens. O baton aprende o tamanho real na primeira compactação automática, ou você define `window` em ~/.baton/config.json.",
        "broken": "🤝 baton: o Claude Code {version} mudou algo de que o baton depende ({checks}). O baton pode ficar calado onde deveria ajudar. Para detalhes, digite `/baton doctor`.",
    },
    "ru": {
        "sentence": "Прочитай {path} и продолжай оттуда.",
        "taking": "🤝 baton: передача готова. Отправь любое сообщение, хватит и точки, и этот чат её подхватит. ({path})",
        "expired": "🤝 baton: метка передачи в этом окне была старше {hours} часов и удалена. "
                   "Чтобы всё равно продолжить, отправь: {sentence}",
        "unavailable": "🤝 baton: передача, отмеченная в этом окне, исчезла или уже не открыта, возможно, её взял другой чат. Этот чат начинается пустым. ({path})",
        "guess": "🤝 baton: размер твоего контекстного окна пока неизвестен, поэтому напоминания исходят из 200 000 токенов. baton узнает настоящий размер при первом автоматическом сжатии, или укажи `window` в ~/.baton/config.json.",
        "broken": "🤝 baton: Claude Code {version} изменил то, на что опирается baton ({checks}). baton может молчать там, где должен помогать. Подробности: набери `/baton doctor`.",
    },
    "tr": {
        "sentence": "{path} dosyasını oku ve oradan devam et.",
        "taking": "🤝 baton: devir hazır. Herhangi bir mesaj gönder, bir nokta yeter, sohbet devri alır. ({path})",
        "expired": "🤝 baton: bu pencerenin devir işareti {hours} saatten eskiydi ve silindi. "
                   "Yine de devam etmek için şunu gönder: {sentence}",
        "unavailable": "🤝 baton: bu pencerede işaretlenen devir artık yok ya da artık açık değil, belki başka bir sohbet devraldı. Bu sohbet boş başlıyor. ({path})",
        "guess": "🤝 baton: bağlam pencerenin boyutu henüz bilinmiyor, bu yüzden hatırlatmalar 200.000 token varsayıyor. baton gerçek boyutu ilk otomatik sıkıştırmada öğrenir, ya da ~/.baton/config.json içinde `window` ayarla.",
        "broken": "🤝 baton: Claude Code {version}, baton'un dayandığı bir şeyi değiştirdi ({checks}). baton yardım etmesi gereken yerde sessiz kalabilir. Ayrıntılar için `/baton doctor` yaz.",
    },
    "uk": {
        "sentence": "Прочитай {path} і продовжуй звідти.",
        "taking": "🤝 baton: передачу підготовлено. Надішли будь-яке повідомлення, вистачить і крапки, і цей чат її підхопить. ({path})",
        "expired": "🤝 baton: мітка передачі в цьому вікні була старша за {hours} годин, тому її видалено. "
                   "Щоб усе ж продовжити, надішли: {sentence}",
        "unavailable": "🤝 baton: передача, позначена в цьому вікні, зникла або вже не відкрита, можливо, її взяв інший чат. Цей чат починається порожнім. ({path})",
        "guess": "🤝 baton: розмір твого контекстного вікна поки невідомий, тому нагадування виходять із 200 000 токенів. baton дізнається справжній розмір під час першого автоматичного стиснення, або вкажи `window` у ~/.baton/config.json.",
        "broken": "🤝 baton: Claude Code {version} змінив те, на що спирається baton ({checks}). baton може мовчати там, де має допомагати. Подробиці: набери `/baton doctor`.",
    },
    "zh-Hans": {
        "sentence": "请阅读 {path}，并从那里继续。",
        "taking": "🤝 baton：交接已就绪。发送任意消息即可，一个句点就够，本聊天会接手。（{path}）",
        "expired": "🤝 baton：此窗口的交接标记已超过 {hours} 小时，已被丢弃。如仍要继续，请发送：{sentence}",
        "unavailable": "🤝 baton：此窗口标记的交接已不存在或不再处于打开状态，可能已被另一个聊天接手。本聊天从空白开始。（{path}）",
        "guess": "🤝 baton：尚不知道你的上下文窗口大小，因此提醒按 200,000 个 token 估算。baton 会在第一次自动压缩时得知真实大小，你也可以在 ~/.baton/config.json 中设置 `window`。",
        "broken": "🤝 baton：Claude Code {version} 改动了 baton 依赖的内容（{checks}）。baton 可能在该提醒时保持沉默。详情请输入 `/baton doctor`。",
    },
    "zh-Hant": {
        "sentence": "請閱讀 {path}，並從那裡繼續。",
        "taking": "🤝 baton：交接已就緒。傳送任意訊息即可，一個句點就夠，本聊天會接手。（{path}）",
        "expired": "🤝 baton：此視窗的交接標記已超過 {hours} 小時，已被捨棄。如仍要繼續，請傳送：{sentence}",
        "unavailable": "🤝 baton：此視窗標記的交接已不存在或不再處於開啟狀態，可能已被另一個聊天接手。本聊天從空白開始。（{path}）",
        "guess": "🤝 baton：尚不知道你的上下文視窗大小，因此提醒按 200,000 個 token 估算。baton 會在第一次自動壓縮時得知真實大小，你也可以在 ~/.baton/config.json 中設定 `window`。",
        "broken": "🤝 baton：Claude Code {version} 改動了 baton 依賴的內容（{checks}）。baton 可能在該提醒時保持沉默。詳情請輸入 `/baton doctor`。",
    },
}

def normalise(value):
    """A language code baton speaks, or "": de_DE.UTF-8 -> de, zh_TW -> zh-Hant, pt_PT -> pt-BR.

    Reads locale names and BCP 47 tags alike: for Chinese the script subtag decides (Hans, Hant),
    else the region (TW, HK, MO mean traditional), else simplified."""
    if not isinstance(value, str):
        return ""
    v = value.split(".")[0].split("@")[0].strip().replace("_", "-").lower()
    if v in ("", "c", "posix"):
        return ""
    parts = v.split("-")
    if parts[0] == "zh":
        if "hans" in parts[1:]:
            return "zh-Hans"
        return "zh-Hant" if any(p in ("hant", "tw", "hk", "mo") for p in parts[1:]) else "zh-Hans"
    if parts[0] == "pt":
        return "pt-BR"
    return parts[0] if parts[0] in MESSAGES else ""
