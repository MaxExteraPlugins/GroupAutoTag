from typing import Any, Dict, List

import json
import threading
import traceback

from java import dynamic_proxy, jclass, jlong
from java.util import ArrayList

from android.view import View as _AView

from org.telegram.messenger import (
    MessagesController,
    MessagesStorage,
    UserConfig,
    ChatObject,
    AndroidUtilities as _AndroidUtilities,
    Utilities as _Utilities,
)
from org.telegram.tgnet import ConnectionsManager
from android.view import Gravity as _Gravity

from base_plugin import BasePlugin
from android_utils import run_on_ui_thread
from client_utils import get_last_fragment, RequestCallback
from hook_utils import find_class
from ui.settings import Header, Switch, Divider, Text, Input
from ui.alert import AlertDialogBuilder
from ui.bulletin import BulletinHelper

__id__ = "GroupAutoTag"
__name__ = "Group Auto Tag"
__description__ = ("[EN]: Automatically sets your custom tag (rank) in groups after you join "
                   "them, if the group allows it. Includes bulk apply for all your groups "
                   "and per-group exclusions.\n\n"
                   "[RU]: Автоматически устанавливает ваш пользовательский тег (звание) в "
                   "группах после вступления, если группа это разрешает. Есть массовая "
                   "установка во все группы и исключения по чатам.")
__author__ = "@itNotMax - @MaxExteraPlugins"
__version__ = "1.0.31"
__icon__ = "MaxExteraPluginsStickers/36"
__min_version__ = "12.10.6"

KEY_AUTO_ENABLED = "auto_enabled"
KEY_TAG = "tag_text"
KEY_EXCEPTIONS = "exceptions"
KEY_APPLIED = "applied_tags"

# Лимит звания сервера/хоста (TagEditCell.blocked при length > 16)
MAX_TAG_LEN = 16

JOIN_REQS = frozenset(("TL_channels_joinChannel", "TL_messages_importChatInvite"))

_lock = threading.Lock()
_plugin_ref = None


class L:
    """Переводы: язык системы/аккаунта, fallback en, затем ключ."""

    _T = {
        # Account
        "current_account": {"ru": "Настраивается для аккаунта: {0}", "en": "Configured for account: {0}"},
        # Categories
        "cat_tags_header": {"ru": "Тег в чатах", "en": "Tags in chats"},
        "btn_default_tag": {"ru": "Тег по умолчанию", "en": "Default tag"},
        "btn_default_tag_sub": {
            "ru": "Нажмите, чтобы задать текст тега",
            "en": "Tap to set the tag text",
        },
        "btn_manage_groups": {"ru": "Управление группами", "en": "Manage groups"},
        "btn_manage_groups_sub": {
            "ru": "Список групп: текущий тег и быстрая установка",
            "en": "Group list: current tag and quick apply",
        },
        "manage_title": {"ru": "Теги в группах", "en": "Tags in groups"},
        "manage_empty": {"ru": "Нет групп в кэше", "en": "No groups in cache"},
        "dlg_set_tag_title": {"ru": "Тег для «{0}»", "en": "Tag for \"{0}\""},
        "remove_tag": {"ru": "Убрать тег", "en": "Remove tag"},
        "no_tag_set": {"ru": "— не задан —", "en": "— not set —"},
        "tag_input_hint": {
            "ru": "До {0} символов; пустое поле уберёт тег",
            "en": "Up to {0} characters; empty removes the tag",
        },
        "cat_automation_header": {"ru": "Автоматизация", "en": "Automation"},
        "switch_join": {"ru": "Ставить при вступлении", "en": "Apply on join"},
        "switch_join_sub": {
            "ru": "При вступлении в группу тег ставится автоматически, если группа разрешает",
            "en": "When you join a group, the tag is applied automatically if allowed",
        },
        "btn_apply_all": {"ru": "Применить ко всем группам", "en": "Apply to all groups"},
        "btn_apply_all_sub": {
            "ru": "Выберите группы и примените тег",
            "en": "Select groups and apply the tag",
        },
        "bulk_select_title": {"ru": "Выберите группы ({0})", "en": "Select groups ({0})"},
        "toggle_all": {"ru": "Все", "en": "All"},
        "select_all": {"ru": "Выбрать все", "en": "Select all"},
        "manage_exceptions_btn": {"ru": "Управлять исключениями", "en": "Manage exclusions"},
        "manage_exceptions_btn_sub": {
            "ru": "Группы, которые никогда не получат автотег",
            "en": "Groups that never receive the auto tag",
        },
        "saved": {"ru": "Сохранено", "en": "Saved"},
        "tag_cleared": {"ru": "Тег очищен", "en": "Tag cleared"},
        "save_short": {"ru": "Установить", "en": "Set"},
        "input_tag": {"ru": "Текст тега", "en": "Tag text"},
        "input_tag_sub": {
            "ru": "До {0} символов; пусто — ничего не устанавливать",
            "en": "Up to {0} characters; empty disables applying",
        },
        "bulk_apply": {"ru": "Применить ко всем группам", "en": "Apply to all groups"},
        "bulk_apply_sub": {
            "ru": "Подходящие группы, кроме списка исключений",
            "en": "Eligible groups, except excluded chats",
        },
        "go": {"ru": "Установить", "en": "Apply"},
        "no_activity": {"ru": "Не удалось открыть диалог", "en": "Can't open dialog"},
        # Bulk results
        "tag_empty_warn": {
            "ru": "Задайте текст тега в настройках выше",
            "en": "Set the tag text in settings above",
        },
        "no_eligible_groups": {
            "ru": "Нет подходящих групп (или всё уже установлено)",
            "en": "No eligible groups (or everything is already set)",
        },
        "bulk_started": {"ru": "Найдено групп: {0}. Начинаю...", "en": "Found {0} groups. Starting..."},
        "bulk_progress": {"ru": "Тег: обработано {0}/{1}", "en": "Tag: processed {0}/{1}"},
        "bulk_result": {
            "ru": "Готово: установлено {0}, ошибок {1}, без права {2}",
            "en": "Done: applied {0}, errors {1}, no permission {2}",
        },
        "bulk_flood_wait": {
            "ru": "Сервер ограничил частоту. Повторите через {0} сек.",
            "en": "Server rate limit. Retry in {0}s.",
        },
        # Auto result
        "auto_ok": {"ru": "Тег «{0}» установлен в «{1}»", "en": "Tag \"{0}\" set in \"{1}\""},
        "auto_fail": {"ru": "Не удалось установить тег в «{0}»: {1}", "en": "Failed to set tag in \"{0}\": {1}"},
        # Exceptions
        "header_exceptions": {"ru": "Исключения", "en": "Exclusions"},
        "add_exceptions": {"ru": "Добавить исключения", "en": "Add exclusions"},
        "add_exceptions_sub": {
            "ru": "Выбрать группы через нативный пикер Telegram",
            "en": "Pick groups via native Telegram picker",
        },
        "exceptions_title": {"ru": "Список исключений", "en": "Exclusions list"},
        "exceptions_sub": {
            "ru": "Эти чаты никогда не получат автотег ({0})",
            "en": "These chats never receive the auto tag ({0})",
        },
        "exceptions_list_header": {"ru": "Исключения ({0})", "en": "Exclusions ({0})"},
        "no_exceptions": {"ru": "Нет исключений", "en": "No exclusions"},
        "no_exceptions_sub": {
            "ru": "Нажмите «Добавить исключения», чтобы выбрать группы",
            "en": "Tap 'Add exclusions' to pick groups",
        },
        "clear_all_exceptions": {"ru": "Очистить все исключения", "en": "Clear all exclusions"},
        "clear_all_confirm_title": {"ru": "Очистить исключения?", "en": "Clear exclusions?"},
        "clear_all_confirm_msg": {
            "ru": "Все исключения для этого аккаунта будут удалены.",
            "en": "All exclusions for this account will be removed.",
        },
        "remove_exception_title": {"ru": "Удалить из исключений?", "en": "Remove from exclusions?"},
        "remove_exception_confirm": {
            "ru": "Удалить «{0}» из списка исключений?",
            "en": "Remove \"{0}\" from exclusions?",
        },
        "remove": {"ru": "Удалить", "en": "Remove"},
        "cancel": {"ru": "Отмена", "en": "Cancel"},
        "clear": {"ru": "Очистить", "en": "Clear"},
        "close": {"ru": "Закрыть", "en": "Close"},
        "exceptions_cleared": {"ru": "Исключения очищены", "en": "Exclusions cleared"},
        "tag_enabled": {"ru": "Автотег включён", "en": "Auto tag on"},
        "tag_disabled": {"ru": "Плагин не меняет тег", "en": "Plugin doesn't change the tag"},
        "no_tag": {"ru": "без тега", "en": "no tag"},
        "tag_is": {"ru": "Тег: {0}", "en": "Tag: {0}"},
        "no_rights": {"ru": "нет прав", "en": "no rights"},
        "keep_existing_log": {
            "ru": "Сохранён существующий тег «{0}» в «{1}»",
            "en": "Kept existing tag \"{0}\" in \"{1}\"",
        },
        "exception_removed": {"ru": "Чат удалён из исключений", "en": "Chat removed from exclusions"},
        "exceptions_added": {"ru": "Добавлено исключений: {0}", "en": "Exclusions added: {0}"},
        "no_new_exceptions": {"ru": "Новых исключений не добавлено", "en": "Nothing new added"},
        # Chat types
        "type_group": {"ru": "Группа", "en": "Group"},
        "type_supergroup": {"ru": "Супергруппа", "en": "Supergroup"},
        "type_channel": {"ru": "Канал", "en": "Channel"},
        "type_user": {"ru": "Личный чат", "en": "Private chat"},
        "unknown_chat": {"ru": "Неизвестный чат", "en": "Unknown chat"},
    }

    @classmethod
    def g(cls, key: str, *args) -> str:
        is_ru = True
        try:
            account = int(UserConfig.selectedAccount)
            mc = MessagesController.getInstance(account)
            if mc is not None:
                code = str(getattr(mc, "suggestedLangCode", "") or "").lower()
                if code.startswith("ru"):
                    is_ru = True
                elif code:
                    is_ru = False
                else:
                    from java.util import Locale
                    is_ru = str(Locale.getDefault().getLanguage()).lower().startswith("ru")
        except Exception:
            pass

        entry = cls._T.get(key)
        if not entry:
            return key
        val = entry.get("ru" if is_ru else "en", entry.get("en", key))
        if args:
            try:
                return val.format(*args)
            except Exception:
                return val
        return val


def _activity():
    try:
        f = get_last_fragment()
        if f is not None:
            return f.getParentActivity()
    except Exception:
        pass
    return None


def _acc_key(key: str, account: int) -> str:
    return "acc_%d_%s" % (int(account), key)


def _err_text(error) -> str:
    try:
        t = str(getattr(error, "text", "") or "")
        return t or "error"
    except Exception:
        return "error"


def _trim_tag(tag: str) -> str:
    return (tag or "").strip()[:MAX_TAG_LEN]


def _get_tag(plugin, account: int) -> str:
    raw = plugin.get_setting(_acc_key(KEY_TAG, account), None)
    if raw is None:
        raw = plugin.get_setting(KEY_TAG, "") or ""
    return str(raw)


def _get_account_setting(plugin, key: str, account: int, default=False):
    val = plugin.get_setting(_acc_key(key, account), None)
    if val is not None:
        return val
    return default


def _get_account_exceptions(plugin, account: int) -> set:
    raw = plugin.get_setting(_acc_key(KEY_EXCEPTIONS, account), None)
    if not raw:
        return set()
    try:
        data = json.loads(str(raw))
        return set(int(x) for x in data if int(x) != 0)
    except Exception:
        return set()


def _save_account_exceptions(plugin, account: int, exceptions: set):
    plugin.set_setting(_acc_key(KEY_EXCEPTIONS, account), json.dumps(sorted(list(exceptions))))


def _get_applied_map(plugin, account: int) -> dict:
    raw = plugin.get_setting(_acc_key(KEY_APPLIED, account), None)
    if not raw:
        return {}
    try:
        data = json.loads(str(raw))
        return {str(k): str(v) for k, v in data.items()}
    except Exception:
        return {}


def _remember_applied(plugin, account: int, did: int, rank: str):
    with _lock:
        m = _get_applied_map(plugin, account)
        m[str(int(did))] = rank
        plugin.set_setting(_acc_key(KEY_APPLIED, account), json.dumps(m))


def _forget_applied(plugin, account: int, did: int):
    with _lock:
        m = _get_applied_map(plugin, account)
        m.pop(str(int(did)), None)
        plugin.set_setting(_acc_key(KEY_APPLIED, account), json.dumps(m))


KEY_RANKS = "ranks_cache"
_ranks_scan_done = set()


def _get_ranks_cache(plugin, account: int) -> dict:
    raw = plugin.get_setting(_acc_key(KEY_RANKS, account), None)
    if not raw:
        return {}
    try:
        return {str(k): str(v) for k, v in json.loads(str(raw)).items()}
    except Exception:
        return {}


def _scan_ranks_background(plugin, account: int):
    """Один батч-запрос channel_users_v2 (участники хранятся только для чатов,
    чьи полные данные хост уже загружал) — без N+1 к БД.

    Заполняет кэш существующих званий; плагин их НЕ перезаписывает (требование:
    не заменять теги, установленные вне плагина)."""
    key = (int(account),)
    if key in _ranks_scan_done:
        return
    _ranks_scan_done.add(key)

    def worker():
        try:
            storage = MessagesStorage.getInstance(int(account))
            db = storage.getDatabase()
            if db is None:
                return
            uid = int(UserConfig.getInstance(int(account)).clientUserId)
            cur = db.queryFinalized("SELECT did, data FROM channel_users_v2 WHERE uid = ?", [jlong(uid)])
            ranks = {}
            while cur.next():
                try:
                    did = int(cur.longValue(0))
                    buf = cur.byteBufferValue(1)
                    if buf is None:
                        continue
                    ctor = buf.readInt32(False)
                    part = find_class("org.telegram.tgnet.TLRPC$ChannelParticipant").TLdeserialize(buf, ctor, False)
                    r = str(getattr(part, "rank", "") or "")
                    if r:
                        ranks[str(did)] = r
                except Exception:
                    continue
                finally:
                    pass
            cur.dispose()
            merged = _get_ranks_cache(plugin, account)
            merged.update(ranks)
            plugin.set_setting(_acc_key(KEY_RANKS, account), json.dumps(merged))
            plugin.log("GroupAutoTag[acc=%d]: ranks scan done, known=%d" % (int(account), len(merged)))
        except Exception as e:
            plugin.log("GroupAutoTag[acc=%d]: ranks scan error: %s" % (int(account), repr(e)))

    threading.Thread(target=worker, daemon=True, name="GroupAutoTag-ranks").start()


def _current_rank_for(plugin, account: int, did: int):
    """Текущий звание чата: приоритет — последнее действие плагина,
    затем найденный серверный ранг из кэша скана."""
    applied = _get_applied_map(plugin, account)
    skey = str(int(did))
    if skey in applied:
        return str(applied[skey]), True  # managed by plugin
    cached = _get_ranks_cache(plugin, account).get(skey, "")
    return cached, False


def _is_group_dialog(did: int, chat) -> bool:
    # Только обычные группы и супергруппы; каналы и личные чаты не трогаем
    if chat is None:
        return False
    if bool(getattr(chat, "left", True)) or bool(getattr(chat, "kicked", False)):
        return False
    if getattr(chat, "deactivated", False):
        return False
    if ChatObject.isChannel(chat):
        return bool(getattr(chat, "megagroup", False))
    return True


def _can_set_own_tag(chat) -> bool:
    # Точная логика хоста: право "edit_rank" у себя есть у владельца или если
    # не запрещено banned/default_banned_rights; админам можно безусловно.
    try:
        if ChatObject.canManageMyTag(chat):
            return True
        rights = getattr(chat, "admin_rights", None)
        return rights is not None and int(getattr(rights, "flags", 0)) != 0
    except Exception:
        return False


def _get_dialog_info(did: int, mc) -> tuple:
    title = ""
    icon = "msg_groups"
    subtext = ""
    try:
        if did < 0:
            chat = mc.getChat(jlong(-did))
            if chat is not None:
                title = str(chat.title or ("ID: %d" % did))
                if ChatObject.isChannel(chat):
                    if getattr(chat, "megagroup", False):
                        icon = "msg_groups"
                        subtext = L.g("type_supergroup")
                    else:
                        icon = "msg_channel"
                        subtext = L.g("type_channel")
                else:
                    icon = "msg_groups"
                    subtext = L.g("type_group")
                if getattr(chat, "username", None):
                    subtext = "@%s • %s" % (chat.username, subtext)
            else:
                title = "ID: %d" % did
                icon = "msg_help"
                subtext = L.g("unknown_chat")
        else:
            user = mc.getUser(jlong(did))
            if user is not None:
                name_parts = []
                if user.first_name:
                    name_parts.append(str(user.first_name))
                if user.last_name:
                    name_parts.append(str(user.last_name))
                title = " ".join(name_parts).strip() or ("ID: %d" % did)
            else:
                title = "ID: %d" % did
            icon = "msg_contacts"
            subtext = L.g("type_user")
    except Exception:
        title = "ID: %d" % did
        icon = "msg_help"
        subtext = ""
    return title, icon, subtext


def _build_rank_request(mc, account: int, did: int, rank: str):
    """Сборка TL_messages_editChatParticipantRank; None если peer/self не готовы."""
    try:
        uc = UserConfig.getInstance(int(account))
        me = uc.getCurrentUser()
        if me is None:
            return None
        req_peer = mc.getInputPeer(jlong(int(did)))
        part_peer = MessagesController.getInputPeer(me)
        if req_peer is None or part_peer is None:
            return None
        req = find_class("org.telegram.tgnet.TLRPC$TL_messages_editChatParticipantRank")()
        req.peer = req_peer
        req.participant = part_peer
        req.rank = rank
        return req
    except Exception:
        return None


def _send_set_rank(plugin, account: int, did: int, rank: str, silent: bool, stats=None,
                   flood_flag=None, after_ui=None):
    """Отправка TL_messages_editChatParticipantRank для одного диалога.

    stats/flood_flag — мутируемые счётчики для массового применения;
    after_ui(ok) вызывается в UI-потоке после ответа сервера.
    Возвращает True если запрос реально отправлен."""
    try:
        acc = int(account)
        mc = MessagesController.getInstance(acc)
        if mc is None:
            if stats is not None:
                stats[1] += 1  # errors
            return False
        chat = mc.getChat(jlong(-int(did)))
        title = str(getattr(chat, "title", "") or ("ID: %d" % int(did))) if chat is not None else str(did)

        req = _build_rank_request(mc, acc, did, rank)
        if req is None:
            if stats is not None:
                stats[1] += 1
            return False

        plugin.log("GroupAutoTag[acc=%d]: set rank '%s' in dialog %d" % (acc, rank, int(did)))

        def on_response(response, error):
            ok = error is None and response is not None
            et = "" if ok else _err_text(error)

            def ui():
                if ok:
                    try:
                        # обновляем локальный кэш рангов как делает хост
                        mc.updateRank(jlong(-int(did)), jlong(int(UserConfig.getInstance(acc).getCurrentUser().id)), rank)
                    except Exception:
                        pass
                    _remember_applied(plugin, acc, int(did), rank)
                    if not silent:
                        BulletinHelper.show_success(L.g("auto_ok", rank, title))
                    else:
                        plugin.log("GroupAutoTag[acc=%d]: rank applied in %d" % (acc, int(did)))
                else:
                    _forget_applied(plugin, acc, int(did))
                    plugin.log("GroupAutoTag[acc=%d]: rank error in %d: %s" % (acc, int(did), et))
                    if not silent:
                        BulletinHelper.show_error(L.g("auto_fail", title, et))
                if stats is not None:
                    if ok:
                        stats[0] += 1
                    elif et.startswith(("CHAT_ADMIN_REQUIRED", "CHAT_WRITE_FORBIDDEN")):
                        stats[2] += 1  # no permission
                    else:
                        stats[1] += 1
                if flood_flag is not None and et.startswith("FLOOD_WAIT"):
                    flood_flag[0] = et
                if after_ui is not None:
                    try:
                        after_ui(ok)
                    except Exception:
                        pass

            run_on_ui_thread(ui)

        ConnectionsManager.getInstance(acc).sendRequest(req, RequestCallback(on_response))
        return True
    except Exception as e:
        plugin.log("GroupAutoTag[acc=%d]: _send_set_rank exception: %s" % (account, repr(e)))
        if stats is not None:
            stats[1] += 1
        return False


def _try_apply_single(plugin, account: int, did: int):
    """Автоустановка после вступления: тихие проверки + один запрос."""
    try:
        tag = _trim_tag(_get_tag(plugin, account))
        if not tag:
            plugin.log("GroupAutoTag[acc=%d]: auto skipped for %d: tag empty" % (int(account), int(did)))
            return
        mc = MessagesController.getInstance(int(account))
        if mc is None:
            return
        chat = mc.getChat(jlong(-int(did)))
        if not _is_group_dialog(-int(did), chat):
            plugin.log("GroupAutoTag[acc=%d]: auto skipped for %d: not a group" % (int(account), int(did)))
            return
        if int(did) in _get_account_exceptions(plugin, account):
            return
        if not _can_set_own_tag(chat):
            plugin.log("GroupAutoTag[acc=%d]: no edit_rank right in %d, skipped" % (account, int(did)))
            return
        applied = _get_applied_map(plugin, account)
        skey = str(int(did))
        if applied.get(skey) == tag:
            return
        # не заменяем теги, установленные вне плагина (требование №5)
        rank, managed = _current_rank_for(plugin, account, int(did))
        if not managed and rank and rank != tag:
            title = str(getattr(chat, "title", "") or did)
            plugin.log("GroupAutoTag[acc=%d]: keeping existing tag '%s' in %d (%s)"
                       % (account, rank, int(did), title))
            run_on_ui_thread(lambda t=title, r=rank: BulletinHelper.show_info(
                L.g("keep_existing_log", r, t)))
            return
        sent = _send_set_rank(plugin, account, int(did), tag, silent=False)
        if not sent:
            plugin.log("GroupAutoTag[acc=%d]: request not built for %d (peer/self missing)" % (int(account), int(did)))
    except Exception as e:
        plugin.log("GroupAutoTag: _try_apply_single exception: %s" % repr(e))
        plugin.log(traceback.format_exc())


def _collect_bulk_candidates(plugin, account: int, tag: str):
    """Возвращает (список did, счётчики пропусков {reason: n})."""
    mc = MessagesController.getInstance(int(account))
    if mc is None:
        return [], {"no_controller": 0}
    exceptions = _get_account_exceptions(plugin, account)
    applied = _get_applied_map(plugin, account)
    result = []
    skipped = {}
    try:
        dd = mc.dialogs_dict
        n = dd.size()
        for i in range(n):
            did = int(dd.keyAt(i))
            if did >= 0 or did == 0:
                continue
            # ВАЖНО: в dialogs_dict лежат Dialog, а не Chat — тип/статус берём
            # только через mc.getChat, иначе поля left/megagroup читаются у Dialog
            # с дефолтами и всё отфильтровывается.
            chat = mc.getChat(jlong(-did))
            if chat is None:
                skipped["chat_not_loaded"] = skipped.get("chat_not_loaded", 0) + 1
                continue
            if did in exceptions:
                skipped["excluded"] = skipped.get("excluded", 0) + 1
                continue
            if not _is_group_dialog(did, chat):
                skipped["not_group"] = skipped.get("not_group", 0) + 1
                continue
            if not _can_set_own_tag(chat):
                skipped["no_right"] = skipped.get("no_right", 0) + 1
                continue
            if applied.get(str(did)) == tag:
                skipped["already_tagged"] = skipped.get("already_tagged", 0) + 1
                continue
            result.append(did)
    except Exception as e:
        plugin.log("GroupAutoTag: _collect_bulk_candidates exception: %s" % repr(e))
    plugin.log("GroupAutoTag[acc=%d]: bulk scan: eligible=%d skipped=%s"
               % (int(account), len(result), skipped))
    return sorted(result), skipped


def _run_bulk_apply(plugin, account: int, targets: List[int], tag: str):
    """Фоновый обход целей c паузой между запросами (без штурма FLOOD_WAIT).

    stats = [ok, errors, no_right]"""
    ok = [0, 0, 0]
    flood_flag = [None]

    try:
        total = len(targets)
        run_on_ui_thread(lambda: BulletinHelper.show_info(L.g("bulk_started", total)))
        processed = 0
        for did in targets:
            if _send_set_rank(plugin, account, did, tag, silent=True, stats=ok, flood_flag=flood_flag):
                processed += 1
                if processed % 20 == 0 and processed < total:
                    def progress(p=processed):
                        BulletinHelper.show_info(L.g("bulk_progress", p, total))
                    run_on_ui_thread(progress)
                # пауза: держим темп ниже лимитов сервера
                threading.Event().wait(0.35)

        # хвост: дать последним ответам долететь до счётчиков
        threading.Event().wait(2.5)

        def show_final():
            try:
                if flood_flag[0]:
                    sec = ""
                    try:
                        sec = flood_flag[0].split("_")[-1]
                    except Exception:
                        pass
                    BulletinHelper.show_info(L.g("bulk_flood_wait", sec or "?"))
                BulletinHelper.show_success(L.g("bulk_result", ok[0], ok[1], ok[2]))
            except Exception:
                pass

        run_on_ui_thread(show_final)
        plugin.log(
            "GroupAutoTag[acc=%d]: bulk finished: sent=%d ok=%d err=%d no_right=%d"
            % (account, processed, ok[0], ok[1], ok[2]))
    except Exception as e:
        plugin.log("GroupAutoTag: _run_bulk_apply exception: %s" % repr(e))
        plugin.log(traceback.format_exc())
        run_on_ui_thread(lambda: BulletinHelper.show_error(L.g("auto_fail", "?", "exception")))


def _make_avatar_view(act, account: int, chat):
    """BackupImageView с фото чата; fallback — цветной AvatarDrawable."""
    from android.widget import LinearLayout
    from android.view import Gravity
    from org.telegram.ui.Components import BackupImageView, AvatarDrawable
    from org.telegram.messenger import AndroidUtilities, ImageLocation

    av = BackupImageView(act)
    size = AndroidUtilities.dp(38)
    # LinearLayout требует именно LinearLayout.LayoutParams,
    # FrameLayout.LayoutParams ломает раскладку строки (пустые клетки)
    params = LinearLayout.LayoutParams(size, size)
    params.gravity = Gravity.CENTER_VERTICAL
    av.setLayoutParams(params)
    try:
        ad = AvatarDrawable()
        ad.setInfo(int(account), chat)
        # setForUserOrChat сам грузит фото и рисует букву-заглушку;
        # ручной imageReceiver.setImage не прогружался в карточках фрагмента
        av.setForUserOrChat(chat, ad)
        av.setRoundRadius(AndroidUtilities.dp(19))
    except Exception:
        pass
    return av


def _get_group_rows(plugin, account: int):
    """Все группы из кэша диалогов (включая каналы-исключения отфильтрованные позже).

    Возвращает список (did, chat)."""
    mc = MessagesController.getInstance(int(account))
    rows = []
    if mc is None:
        return rows
    dd = mc.dialogs_dict
    n = dd.size()
    for i in range(n):
        did = int(dd.keyAt(i))
        if did >= 0 or did == 0:
            continue
        chat = mc.getChat(jlong(-did))
        if chat is None or bool(getattr(chat, "left", True)) or bool(getattr(chat, "kicked", False)):
            continue
        if getattr(chat, "deactivated", False):
            continue
        # только обычные группы и супергруппы
        if ChatObject.isChannel(chat) and not bool(getattr(chat, "megagroup", False)):
            continue
        rows.append((did, chat))
    return sorted(rows, key=lambda r: r[0])


def _show_tag_input_dialog(plugin, account: int, did: int, chat_title: str, current_tag: str,
                           refresh_cb=None):
    try:
        act = _activity()
        if act is None:
            run_on_ui_thread(lambda: BulletinHelper.show_error(L.g("no_activity")))
            return
        from android.widget import LinearLayout, EditText, TextView
        from android.view import Gravity
        from android.text import InputFilter
        from org.telegram.ui.ActionBar import Theme
        from org.telegram.messenger import AndroidUtilities

        dp = AndroidUtilities.dp
        layout = LinearLayout(act)
        layout.setOrientation(LinearLayout.VERTICAL)
        layout.setPadding(dp(24), dp(10), dp(24), 0)

        hint = TextView(act)
        hint.setText(L.g("tag_input_hint", MAX_TAG_LEN))
        hint.setTextSize(13.0)
        hint.setTextColor(Theme.getColor(Theme.key_dialogTextGray3))
        layout.addView(hint)

        et = EditText(act)
        et.setText(current_tag or "")
        et.setSelection(len(current_tag or ""))
        et.setTextSize(17.0)
        et.setTextColor(Theme.getColor(Theme.key_dialogTextBlack))
        et.setSingleLine(True)
        et.setFilters([InputFilter.LengthFilter(MAX_TAG_LEN)])
        et.setBackground(None)
        lp = LinearLayout.LayoutParams(-1, -2)
        lp.topMargin = dp(12)
        et.setLayoutParams(lp)
        layout.addView(et)

        b = AlertDialogBuilder(act)
        b.set_title(L.g("dlg_set_tag_title", chat_title))
        b.set_view(layout)

        def do_save(d, w):
            new_tag = _trim_tag(str(et.getText() or ""))
            d.dismiss()

            def save_async():
                if not new_tag:
                    _forget_applied(plugin, int(account), int(did))
                sent = _send_set_rank(plugin, int(account), int(did), new_tag, silent=False)
                if sent and refresh_cb is not None:
                    # ВАЖНО: refresh трогает view строки — только с UI-потока
                    run_on_ui_thread(lambda: refresh_cb(new_tag))

            threading.Thread(target=save_async, daemon=True).start()

        b.set_positive_button(L.g("go"), do_save)
        b.set_negative_button(L.g("cancel"), lambda d, w: d.dismiss())
        if current_tag:
            b.set_neutral_button(
                L.g("remove_tag"),
                lambda d, w: (
                    d.dismiss(),
                    _forget_applied(plugin, int(account), int(did)),
                    threading.Thread(
                        target=_send_set_rank,
                        args=(plugin, int(account), int(did), "", False),
                        daemon=True).start()),
            )
        b.show()
    except Exception as e:
        plugin.log("GroupAutoTag: _show_tag_input_dialog exception: %s" % repr(e))
        plugin.log(traceback.format_exc())


def _show_default_tag_dialog(plugin, account: int):
    """Диалог «Тег по умолчанию»: сохраняет текст в настройку, ничего не отправляет."""
    try:
        act = _activity()
        if act is None:
            run_on_ui_thread(lambda: BulletinHelper.show_error(L.g("no_activity")))
            return
        from android.widget import LinearLayout, EditText, TextView
        from android.text import InputFilter
        from org.telegram.ui.ActionBar import Theme
        from org.telegram.messenger import AndroidUtilities

        dp = AndroidUtilities.dp
        current = _trim_tag(_get_tag(plugin, account))

        layout = LinearLayout(act)
        layout.setOrientation(LinearLayout.VERTICAL)
        layout.setPadding(dp(24), dp(10), dp(24), 0)

        hint = TextView(act)
        hint.setText(L.g("tag_input_hint", MAX_TAG_LEN))
        hint.setTextSize(13.0)
        hint.setTextColor(Theme.getColor(Theme.key_dialogTextGray3))
        layout.addView(hint)

        et = EditText(act)
        et.setText(current)
        et.setSelection(len(current))
        et.setTextSize(17.0)
        et.setTextColor(Theme.getColor(Theme.key_dialogTextBlack))
        et.setSingleLine(True)
        et.setFilters([InputFilter.LengthFilter(MAX_TAG_LEN)])
        et.setBackground(None)
        lp = LinearLayout.LayoutParams(-1, -2)
        lp.topMargin = dp(12)
        et.setLayoutParams(lp)
        layout.addView(et)

        b = AlertDialogBuilder(act)
        b.set_title(L.g("btn_default_tag"))
        b.set_view(layout)

        def do_save(d, w):
            new_tag = _trim_tag(str(et.getText() or ""))
            d.dismiss()
            old_tag = _trim_tag(_get_tag(plugin, account))
            plugin.set_setting(_acc_key(KEY_TAG, account), new_tag, reload_settings=True)
            if new_tag:
                BulletinHelper.show_success(L.g("saved"))
            else:
                BulletinHelper.show_info(L.g("tag_cleared"))

            if new_tag and new_tag != old_tag:
                # req2: новый дефолт автоматически расходится по группам,
                # УЖЕ управляемым плагином. Группы с чужими кастомными тегами
                # не трогаем (req3/req5); в первый раз applied пуст — ничего
                # не заменяется.
                targets = []
                excs = _get_account_exceptions(plugin, account)
                applied = _get_applied_map(plugin, account)
                mc = MessagesController.getInstance(int(account))
                for did, chat in _get_group_rows(plugin, account):
                    if did in excs or not _can_set_own_tag(chat):
                        continue
                    if str(did) not in applied:
                        continue  # нет под управлением плагина
                    if mc is not None:
                        c = mc.getChat(jlong(-did))
                        if c is None or bool(getattr(c, "left", True)) or bool(getattr(c, "kicked", False)):
                            continue
                    targets.append(did)
                if targets:
                    plugin.log("GroupAutoTag[acc=%d]: propagate default '%s' to %d managed groups"
                               % (int(account), new_tag, len(targets)))
                    threading.Thread(
                        target=_run_bulk_apply, args=(plugin, int(account), targets, new_tag),
                        daemon=True, name="GroupAutoTag-propagate").start()
                else:
                    plugin.log("GroupAutoTag[acc=%d]: no managed groups to propagate default" % int(account))

        b.set_positive_button(L.g("save_short"), do_save)
        b.set_negative_button(L.g("cancel"), lambda d, w: d.dismiss())
        if current:
            b.set_neutral_button(
                L.g("remove_tag"),
                lambda d, w: (
                    d.dismiss(),
                    plugin.set_setting(_acc_key(KEY_TAG, account), "", reload_settings=True),
                    BulletinHelper.show_info(L.g("tag_cleared"))))
        b.show()
    except Exception as e:
        plugin.log("GroupAutoTag: _show_default_tag_dialog exception: %s" % repr(e))
        plugin.log(traceback.format_exc())


def _sub_label_for(plugin, account: int, did: int):
    """Подпись статуса тега чата:
    а) 'тег по умолчанию' — если ставится плагином и равен дефолту;
    б) сам тег — если кастомный; в) 'без тега'."""
    rank, managed = _current_rank_for(plugin, account, did)
    default_tag = _trim_tag(_get_tag(plugin, account))
    if managed and default_tag and rank == default_tag:
        return L.g("btn_default_tag"), rank
    if rank:
        return rank, rank
    return L.g("no_tag"), ""


def _open_tags_manager(plugin, account: int):
    """Список групп карточками в UniversalFragment: аватар + название + текущий тег;
    клик — быстрая установка тега без диалогов поверх списка."""

    def make_rows(ctx, items, UItem):
        from android.widget import LinearLayout, TextView, EditText
        from android.view import Gravity
        from android.text import InputFilter
        from org.telegram.ui.ActionBar import Theme
        from org.telegram.messenger import AndroidUtilities

        dp = AndroidUtilities.dp
        _scan_ranks_background(plugin, account)
        # показываем только группы, где право на смену тега реально есть
        # и где автотег не выключен пользователем (исключения)
        excs = _get_account_exceptions(plugin, account)
        rows = [r for r in _get_group_rows(plugin, account)
                if _can_set_own_tag(r[1]) and r[0] not in excs]
        if not rows:
            BulletinHelper.show_info(L.g("manage_empty"))
            return

        card_bg = Theme.createRoundRectDrawable(dp(14), Theme.getColor(Theme.key_windowBackgroundWhite))

        for did, chat in rows:
            title = str(getattr(chat, "title", "") or ("ID %d" % did))
            cur, _m = _current_rank_for(plugin, account, did)
            sub_text, colored = _sub_label_for(plugin, account, did)

            # карточка: аватар + название; ниже поле тега и две иконки —
            # сохранить (галочка) и удалить (корзина)
            card = LinearLayout(ctx)
            card.setOrientation(LinearLayout.VERTICAL)
            card.setPadding(dp(12), dp(10), dp(12), dp(10))
            card.setBackground(card_bg)

            head = LinearLayout(ctx)
            head.setOrientation(LinearLayout.HORIZONTAL)
            head.setGravity(Gravity.CENTER_VERTICAL)

            avatar_holder = LinearLayout(ctx)
            avatar_holder.setGravity(Gravity.CENTER_VERTICAL)
            avatar_holder.addView(_make_avatar_view(act=ctx, account=int(account), chat=chat))
            head.addView(avatar_holder)

            name_col = LinearLayout(ctx)
            name_col.setOrientation(LinearLayout.VERTICAL)
            lp_col = LinearLayout.LayoutParams(0, -2, 1.0)
            lp_col.leftMargin = dp(14)
            head.addView(name_col, lp_col)

            tv = TextView(ctx)
            tv.setText(title)
            tv.setTextSize(16.0)
            tv.setTypeface(AndroidUtilities.bold())
            tv.setTextColor(Theme.getColor(Theme.key_windowBackgroundWhiteBlackText))
            tv.setSingleLine(True)
            tv.setLayoutParams(LinearLayout.LayoutParams(-1, -2))
            name_col.addView(tv)

            sub = TextView(ctx)
            sub.setText(sub_text)
            sub.setTextSize(13.0)
            sub.setTextColor(
                Theme.getColor(Theme.key_windowBackgroundWhiteBlueText if colored else Theme.key_dialogTextGray3))
            sub.setSingleLine(True)
            sub.setLayoutParams(LinearLayout.LayoutParams(-1, -2))
            name_col.addView(sub)

            card.addView(head)

            editor = LinearLayout(ctx)
            editor.setOrientation(LinearLayout.HORIZONTAL)
            editor.setGravity(Gravity.CENTER_VERTICAL)
            lp_editor = LinearLayout.LayoutParams(-1, -2)
            lp_editor.topMargin = dp(8)
            editor.setLayoutParams(lp_editor)

            et = EditText(ctx)
            et.setText(cur)
            et.setTextSize(15.0)
            et.setTextColor(Theme.getColor(Theme.key_windowBackgroundWhiteBlackText))
            et.setHintTextColor(Theme.getColor(Theme.key_dialogTextGray3))
            et.setHint(L.g("no_tag_set"))
            et.setSingleLine(True)
            et.setFilters([InputFilter.LengthFilter(MAX_TAG_LEN)])
            try:
                # визуально выделенное поле ввода
                et.setBackground(Theme.createRoundRectDrawable(
                    dp(12), Theme.multAlpha(Theme.getColor(Theme.key_dialogTextGray3), 0.12)))
                et.setPadding(dp(10), dp(7), dp(10), dp(7))
            except Exception:
                pass
            editor.addView(et, LinearLayout.LayoutParams(0, -2, 1.0))

            def refresh_sub(ok, new_value, target_sub, ref_did):
                if not ok:
                    return
                # подпись по единым правилам: дефолт/кастом/без тега
                text, colored = _sub_label_for(plugin, account, int(ref_did))
                target_sub.setText(text)
                target_sub.setTextColor(Theme.getColor(
                    Theme.key_windowBackgroundWhiteBlueText if colored else Theme.key_dialogTextGray3))

            def run_send(send_did, new_value, target_sub):
                if not new_value:
                    _forget_applied(plugin, int(account), int(send_did))
                _send_set_rank(
                    plugin, int(account), int(send_did), new_value, silent=False,
                    after_ui=lambda ok: refresh_sub(ok, new_value, target_sub, send_did))

            def make_save(save_did, save_et, target_sub):
                def on_save(v=None):
                    AndroidUtilities.hideKeyboard(save_et)
                    threading.Thread(
                        target=run_send,
                        args=(save_did, _trim_tag(str(save_et.getText() or "")), target_sub),
                        daemon=True).start()
                return on_save

            def make_remove(rm_did, rm_et, target_sub):
                def on_remove(v=None):
                    AndroidUtilities.hideKeyboard(rm_et)
                    rm_et.setText("")
                    threading.Thread(
                        target=run_send, args=(rm_did, "", target_sub), daemon=True).start()
                return on_remove

            from android.widget import ImageView as _ImageView
            from android.graphics import PorterDuff as _PorterDuff
            from org.telegram.messenger import R as _R

            src_in = _PorterDuff.Mode.SRC_IN
            icon_size = dp(34)

            def make_icon(res_id, tint, bg_color):
                btn = _ImageView(ctx)
                btn.setImageResource(res_id)
                btn.setScaleType(_ImageView.ScaleType.CENTER)
                try:
                    btn.setColorFilter(tint, src_in)
                except Exception:
                    pass
                try:
                    btn.setBackground(Theme.createRoundRectDrawable(dp(10), bg_color))
                except Exception:
                    pass
                return btn

            accent = Theme.getColor(Theme.key_featuredStickers_addButton)
            red = Theme.getColor(Theme.key_text_RedBold)

            save_btn = make_icon(_R.drawable.ic_ab_done, -1, accent)
            lp_save = LinearLayout.LayoutParams(icon_size, icon_size)
            lp_save.leftMargin = dp(8)
            _set_click_listener(save_btn, make_save(did, et, sub))
            editor.addView(save_btn, lp_save)

            remove_btn = make_icon(_R.drawable.msg_delete, red, Theme.multAlpha(red, 0.12))
            lp_remove = LinearLayout.LayoutParams(icon_size, icon_size)
            lp_remove.leftMargin = dp(6)
            _set_click_listener(remove_btn, make_remove(did, et, sub))
            editor.addView(remove_btn, lp_remove)

            # сброс до тега по умолчанию — явное действие пользователя,
            # перезаписывает кастомный тег этой группы
            reset_btn = make_icon(_R.drawable.msg_retry, accent, Theme.multAlpha(accent, 0.12))
            lp_reset = LinearLayout.LayoutParams(icon_size, icon_size)
            lp_reset.leftMargin = dp(6)

            def make_reset(reset_did, reset_et, target_sub):
                def on_reset(v=None):
                    dtag = _trim_tag(_get_tag(plugin, account))
                    if not dtag:
                        BulletinHelper.show_info(L.g("tag_empty_warn"))
                        return
                    # визуально как у удаления: поле сразу показывает дефолт
                    AndroidUtilities.hideKeyboard(reset_et)
                    reset_et.setText(dtag)
                    threading.Thread(
                        target=run_send, args=(reset_did, dtag, target_sub), daemon=True).start()
                return on_reset

            _set_click_listener(reset_btn, make_reset(did, et, sub))
            editor.addView(reset_btn, lp_reset)

            card.addView(editor)

            # Рецепт как в KangelPluginsManager.pickers._build_row_view:
            # адаптерMeasure'-ит только верхний кастом-вью, поэтому карточка
            # живёт во внешней обёртке FrameLayout с явными MATCH × WRAP.
            from android.widget import FrameLayout as _FrameLayout
            wrapper = _FrameLayout(ctx)
            wrapper.setPadding(0, 0, 0, dp(6))
            wrapper.addView(card, _FrameLayout.LayoutParams(-1, -2))
            items.add(UItem.asCustom(wrapper))
            spacer = UItem.asSpace(dp(8))
            try:
                spacer.setTransparent(True)
            except Exception:
                pass
            items.add(spacer)

    def _ui():
        rows_present = bool([r for r in _get_group_rows(plugin, account) if _can_set_own_tag(r[1])])
        if not rows_present:
            BulletinHelper.show_info(L.g("manage_empty"))
            return
        _present_group_list(plugin, L.g("manage_title"), make_rows)

    run_on_ui_thread(_ui)


_ANDROID_GONE = 8
_ANDROID_VISIBLE = 0


class _RowClickListener(dynamic_proxy(_AView.OnClickListener)):
    def __init__(self, cb):
        # ВАЖНО: без вызова super().__init__() Chaquopy не инициализирует
        # java-объект ('_chaquopy_this') и прокси нельзя передать в setOnClickListener
        super().__init__()
        self._cb = cb

    def onClick(self, v):
        try:
            self._cb(v)
        except Exception:
            pass


# живые экраны списков плагина (holder'ы с "frag"): снимаются с учёта
# в delegate.onFragmentDestroy, а «хвосты» зачищаются перед показом нового
# экрана (_purge_live_list_frags) и при выгрузке плагина
_live_list_frags = []


def _purge_live_list_frags():
    for holder in list(_live_list_frags):
        frag = holder.get("frag")
        if frag is None:
            continue
        try:
            frag.removeSelfFromStack(True)
            _live_list_frags.remove(holder)
        except Exception:
            try:
                _live_list_frags.remove(holder)
            except Exception:
                pass


def _purge_buried_list_frags():
    """Убираем «похороненные» экраны: живой держатель есть, но фрагмент
    уже НЕ верхний в своём стеке (ушли со экрана, не закрыв его).
    Именно они «мигают» нижним слоем при переходах между чатами/каналами."""
    for holder in list(_live_list_frags):
        frag = holder.get("frag")
        if frag is None:
            continue
        try:
            layout = frag.getParentLayout()
            stack = layout.getFragmentStack() if layout is not None else None
            n = stack.size() if stack is not None else 0
            idx = -1
            for i in range(n):
                if stack.get(i) == frag:
                    idx = i
                    break
            if idx < 0:
                # фрагмента нет ни в одном стеке — мусор в реестре
                _live_list_frags.remove(holder)
            elif idx < n - 1:
                # похоронен: снимаем со стека целиком
                _live_list_frags.remove(holder)
                frag.removeSelfFromStack(True)
                ref = globals().get("_plugin_ref")
                if ref is not None:
                    ref.log("GroupAutoTag: purged buried list fragment")
        except Exception:
            pass


_sweep_thread_started = {"v": False}


def _ensure_fragment_sweeper():
    """Лёгкий фоновый свипер (без хуков): раз в 3с проверяет только если
    есть зарегистрированные экраны; в обычное время — ноль работы."""
    if _sweep_thread_started["v"]:
        return
    _sweep_thread_started["v"] = True

    def loop():
        import time
        while True:
            time.sleep(3.0)
            if not _live_list_frags:
                continue
            run_on_ui_thread(_purge_buried_list_frags)

    threading.Thread(target=loop, daemon=True,
                     name="GroupAutoTag-frag-sweep").start()


def _set_click_listener(view, cb):
    view.setOnClickListener(_RowClickListener(cb))


_universal_cache: Dict[str, Any] = {}


def _universal_classes():
    if "classes" not in _universal_cache:
        base = "com.exteragram.messenger.plugins.ui.components.templates.UniversalFragment"
        _universal_cache["classes"] = (
            find_class(base),
            find_class(base + "$UniversalFragmentDelegate"),
        )
    return _universal_cache["classes"]


class _Cb2(dynamic_proxy(_Utilities.Callback2)):
    def __init__(self, fn):
        super().__init__()
        self._fn = fn

    def run(self, *args):
        self._fn(*args)


class _Cb5(dynamic_proxy(_Utilities.Callback5)):
    def __init__(self, fn):
        super().__init__()
        self._fn = fn

    def run(self, *args):
        self._fn(*args)


class _Cb5R(dynamic_proxy(_Utilities.Callback5Return)):
    def __init__(self, fn):
        super().__init__()
        self._fn = fn

    def run(self, *args):
        return self._fn(*args)


def _present_group_list(plugin, title: str, make_rows, actions=None) -> None:
    """Экран списка на UniversalFragment (паттерн KangelPluginsManager).

    beforeCreateView возвращает FrameLayout с собственным UniversalRecyclerView,
    чей fill-колбэк наполняет карточки через UItem.asCustom; actions — необязательная
    нижняя панель кнопок над ресайклером.
    Возвращает True из action-колбэка — экран закрывается."""
    holder = {}
    # живые фрагменты плагина: чистим стек, чтобы при свайпе между чатами
    # не «мигала» карточка из нижних слоёв стека ActionBarLayout
    _live_list_frags.append(holder)

    def _ui():
        try:
            # зачищаем «хвосты» прошлых экранов плагина: если предыдущий
            # список остался в стеке ниже (пользователь ушёл без закрытия),
            # он может «мигать» при свайпе между чатами
            _purge_live_list_frags()
            last = get_last_fragment()
            if last is None:
                return
            template_cls, iface_cls = _universal_classes()
            UItem = jclass("org.telegram.ui.Components.UItem")
            urv_cls = jclass("org.telegram.ui.Components.UniversalRecyclerView")

            def fill_cb(items, adapter):
                try:
                    make_rows(last.getContext(), items, UItem)
                except Exception as e:
                    plugin.log("GroupAutoTag: make_rows exception: %s" % repr(e))
                    plugin.log(traceback.format_exc())

            class Delegate(dynamic_proxy(iface_cls)):
                def __init__(self):
                    super().__init__()

                def getTitle(self):
                    return title

                def onFragmentDestroy(self):
                    # экран закрыт (кнопкой «назад» или finishFragment) —
                    # снимаем его с учёта живых экранов плагина
                    try:
                        if holder in _live_list_frags:
                            _live_list_frags.remove(holder)
                    except Exception:
                        pass

                def beforeCreateView(self):
                    from android.widget import FrameLayout
                    from org.telegram.ui.ActionBar import Theme
                    from org.telegram.ui.Components import LayoutHelper
                    frag_now = get_last_fragment()
                    if frag_now is None:
                        return None
                    ctx = frag_now.getContext()
                    content = FrameLayout(ctx)
                    content.setBackgroundColor(Theme.getColor(Theme.key_windowBackgroundGray))
                    dp = _AndroidUtilities.dp
                    bottom_pad = dp(8)
                    recycler = urv_cls(
                        frag_now,
                        _Cb2(fill_cb),
                        _Cb5(lambda *args: None),
                        _Cb5R(lambda *args: False),
                    )
                    try:
                        recycler.setSections()
                        recycler.setClipToPadding(False)
                        recycler.setPadding(0, dp(8), 0, bottom_pad)
                    except Exception:
                        pass
                    try:
                        adapter = recycler.adapter
                        if adapter is not None and hasattr(adapter, "setApplyBackground"):
                            adapter.setApplyBackground(False)
                    except Exception:
                        pass
                    content.addView(recycler, LayoutHelper.createFrame(-1, -1))

                    if actions:
                        from android.widget import LinearLayout, TextView, Space
                        bar = LinearLayout(ctx)
                        bar.setOrientation(LinearLayout.HORIZONTAL)
                        bar.setGravity(_Gravity.CENTER_VERTICAL)
                        bar.setPadding(dp(12), 0, dp(12), 0)

                        def pill_button(label_text, cb_fn):
                            btn = TextView(ctx)
                            btn.setText(str(label_text))
                            btn.setTextSize(15.0)
                            btn.setTypeface(_AndroidUtilities.bold())
                            btn.setTextColor(
                                Theme.getColor(Theme.key_featuredStickers_addButton))
                            bg = Theme.createRoundRectDrawable(
                                dp(18),
                                Theme.multAlpha(Theme.getColor(Theme.key_featuredStickers_addButton), 0.12))
                            btn.setBackground(bg)
                            btn.setPadding(dp(16), dp(8), dp(16), dp(8))
                            btn.setGravity(_Gravity.CENTER)

                            def on_click(v=None):
                                result = None
                                try:
                                    result = cb_fn()
                                except Exception as e:
                                    plugin.log("GroupAutoTag: action exception: %s" % repr(e))
                                if result is True:
                                    frag_ref = holder.get("frag")
                                    if frag_ref is not None:
                                        frag_ref.finishFragment()

                            btn.setOnClickListener(_RowClickListener(on_click))
                            return btn

                        if len(actions) == 1:
                            # одиночное главное действие: горизонтальная полоса
                            # на всю ширину (с полями), узкая, яркая, белый текст
                            from android.widget import TextView as _TV
                            big = _TV(ctx)
                            big.setText(str(actions[0][0]))
                            big.setTextSize(16.0)
                            big.setTypeface(_AndroidUtilities.bold())
                            big.setTextColor(-1)
                            big.setGravity(_Gravity.CENTER)
                            try:
                                big.setBackground(Theme.createRoundRectDrawable(
                                    dp(14), Theme.getColor(Theme.key_featuredStickers_addButton)))
                            except Exception:
                                pass
                            _single_cb = actions[0][1]
                            def _on_big_click(_v=None, _cb=_single_cb):
                                result = False
                                try:
                                    result = _cb()
                                except Exception as e:
                                    plugin.log("GroupAutoTag: action exception: %s" % repr(e))
                                if result is True:
                                    frag_ref = holder.get("frag")
                                    if frag_ref is not None:
                                        frag_ref.finishFragment()
                            big.setOnClickListener(_RowClickListener(_on_big_click))
                            bar = big
                            # явный FrameLayout.LayoutParams вместо LayoutHelper —
                            # без зависимости от перегрузок createFrame при мера
                            lp_big = FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT,
                                                              _AndroidUtilities.dp(46))
                            lp_big.gravity = _Gravity.BOTTOM
                            lp_big.setMargins(_AndroidUtilities.dp(20), 0,
                                              _AndroidUtilities.dp(20), _AndroidUtilities.dp(12))
                            content.addView(bar, lp_big)
                        else:
                            bar.setBackground(Theme.createRoundRectDrawable(
                                dp(18), Theme.getColor(Theme.key_windowBackgroundWhite)))
                            bar.setPadding(dp(14), dp(8), dp(14), dp(8))
                            bar.addView(pill_button(actions[0][0], actions[0][1]),
                                        LinearLayout.LayoutParams(-2, -2))
                            bar.addView(Space(ctx), LinearLayout.LayoutParams(0, 1, 1.0))
                            bar.addView(pill_button(actions[-1][0], actions[-1][1]),
                                        LinearLayout.LayoutParams(-2, -2))
                            content.addView(bar, LayoutHelper.createFrame(
                                -1, dp(56), _Gravity.BOTTOM, dp(10), 0, dp(10), dp(12)))
                        bottom_pad = dp(84)
                        recycler.setPadding(0, dp(8), 0, bottom_pad)

                    return content

            frag = template_cls(Delegate())
            holder["frag"] = frag
            last.presentFragment(frag)
            try:
                frag.setTitle(title, False, 0)
            except Exception:
                pass
            holder["presented"] = True
        except Exception as e:
            plugin.log("GroupAutoTag: _present_group_list exception: %s" % repr(e))
            plugin.log(traceback.format_exc())

    run_on_ui_thread(_ui)


def _open_bulk_select(plugin, account: int):
    """Экран выбора групп для массовой установки в UniversalFragment:
    аватар + название + чекбокс справа; снизу кнопки «Все» и «Установить».

    По умолчанию отмечены все, кроме чатов с уже тем же тегом и исключений."""

    class RowState:
        __slots__ = ("did", "chat", "cell")

    state = {"rows": []}
    tag_holder = {}

    def make_rows(ctx, items, UItem):
        from android.widget import LinearLayout, TextView, FrameLayout as _FL
        from android.view import Gravity
        from org.telegram.messenger import AndroidUtilities
        from org.telegram.ui.ActionBar import Theme
        from org.telegram.ui.Components import CheckBoxSquare as _CheckBox

        dp = AndroidUtilities.dp
        applied = _get_applied_map(plugin, account)
        exceptions = _get_account_exceptions(plugin, account)
        tag = tag_holder["tag"]
        # fill может вызываться повторно адаптером — не дублируем строки
        state["rows"] = []
        card_bg = Theme.createRoundRectDrawable(dp(14), Theme.getColor(Theme.key_windowBackgroundWhite))

        def any_unchecked():
            return any(not rs.cell.isChecked() for rs in state["rows"])

        # верхняя карточка «Выбрать все» с квадратиком-мастером
        sel_row = LinearLayout(ctx)
        sel_row.setOrientation(LinearLayout.HORIZONTAL)
        sel_row.setGravity(Gravity.CENTER_VERTICAL)
        sel_row.setPadding(dp(12), dp(10), dp(12), dp(10))
        sel_row.setBackground(card_bg)

        sel_title = TextView(ctx)
        sel_title.setText(L.g("select_all"))
        sel_title.setTextSize(16.0)
        sel_title.setTypeface(AndroidUtilities.bold())
        sel_title.setTextColor(Theme.getColor(Theme.key_windowBackgroundWhiteBlackText))
        sel_title.setSingleLine(True)
        sel_title.setLayoutParams(LinearLayout.LayoutParams(-1, -2))
        sel_row.addView(sel_title, LinearLayout.LayoutParams(0, -2, 1.0))

        master_cb = _CheckBox(ctx, False)
        master_cb.setChecked(True, False)  # по умолчанию все отмечены
        lp_cb = LinearLayout.LayoutParams(dp(22), dp(22))
        lp_cb.leftMargin = dp(8)
        sel_row.addView(master_cb, lp_cb)

        state["master"] = master_cb

        def make_select_all():
            # чередование фиксируем явным флагом: первое нажатие — СТАВИТЬ все,
            # второе — снимать (и так по кругу), независимо от отдельных кликов
            flip = {"value": True}

            def on_select_all(v=None):
                new_value = not flip["value"]
                flip["value"] = new_value
                for rs in state["rows"]:
                    rs.cell.setChecked(new_value, False)
                master_cb.setChecked(new_value, False)
            return on_select_all

        _set_click_listener(sel_row, make_select_all())

        wrapper_all = _FL(ctx)
        wrapper_all.setPadding(0, 0, 0, dp(6))
        wrapper_all.addView(sel_row, _FL.LayoutParams(-1, -2))
        items.add(UItem.asCustom(wrapper_all))
        spacer_hdr = UItem.asSpace(dp(6))
        try:
            spacer_hdr.setTransparent(True)
        except Exception:
            pass
        items.add(spacer_hdr)

        for did, chat in _get_group_rows(plugin, account):
            try:
                rs = RowState()
                rs.did = did
                rs.chat = chat
                default_checked = did not in exceptions and applied.get(str(did)) != tag

                # та же композиция, что в рабочем экране исключений:
                # [аватар | название+подпись | ползунок справа]
                wrapper = LinearLayout(ctx)
                wrapper.setOrientation(LinearLayout.HORIZONTAL)
                wrapper.setGravity(Gravity.CENTER_VERTICAL)
                wrapper.setPadding(dp(12), dp(4), dp(12), dp(4))
                wrapper.setBackground(card_bg)

                avatar_holder = LinearLayout(ctx)
                avatar_holder.setGravity(Gravity.CENTER_VERTICAL)
                avatar_holder.addView(_make_avatar_view(ctx, int(account), chat))
                wrapper.addView(avatar_holder)

                name_col = LinearLayout(ctx)
                name_col.setOrientation(LinearLayout.VERTICAL)
                lp_col = LinearLayout.LayoutParams(0, -2, 1.0)
                lp_col.leftMargin = dp(14)
                wrapper.addView(name_col, lp_col)

                title = str(getattr(chat, "title", "") or ("ID %d" % did))
                is_mega = ChatObject.isChannel(chat) and bool(getattr(chat, "megagroup", False))
                base_sub = L.g("type_supergroup") if is_mega else L.g("type_group")
                cur = applied.get(str(did), "")
                if cur:
                    base_sub = "%s • %s" % (base_sub, cur)

                tv = TextView(ctx)
                tv.setText(title)
                tv.setTextSize(16.0)
                tv.setTextColor(Theme.getColor(Theme.key_windowBackgroundWhiteBlackText))
                tv.setSingleLine(True)
                tv.setLayoutParams(LinearLayout.LayoutParams(-1, -2))
                name_col.addView(tv)

                sub_tv = TextView(ctx)
                sub_tv.setText(base_sub)
                sub_tv.setTextSize(13.0)
                sub_tv.setTextColor(Theme.getColor(
                    Theme.key_windowBackgroundWhiteBlueText if cur else Theme.key_dialogTextGray3))
                sub_tv.setSingleLine(True)
                sub_tv.setLayoutParams(LinearLayout.LayoutParams(-1, -2))
                name_col.addView(sub_tv)

                sw = _CheckBox(ctx, False)
                sw.setChecked(bool(default_checked), False)
                rs.cell = sw
                lp_sw = LinearLayout.LayoutParams(dp(22), dp(22))
                lp_sw.leftMargin = dp(8)
                wrapper.addView(sw, lp_sw)

                def make_toggle(row_state):
                    def on_toggle(v=None):
                        row_state.cell.setChecked(not row_state.cell.isChecked(), True)
                        try:
                            state["master"].setChecked(not any_unchecked(), False)
                        except Exception:
                            pass
                    return on_toggle

                _set_click_listener(wrapper, make_toggle(rs))
            except Exception as e:
                plugin.log("GroupAutoTag[acc=%d]: bulk row error did=%d: %s" % (int(account), int(did), repr(e)))
                continue

            outer = _FL(ctx)
            outer.setPadding(0, 0, 0, dp(6))
            outer.addView(wrapper, _FL.LayoutParams(-1, -2))
            items.add(UItem.asCustom(outer))
            spacer = UItem.asSpace(dp(8))
            try:
                spacer.setTransparent(True)
            except Exception:
                pass
            items.add(spacer)

            state["rows"].append(rs)

    def _ui():
        tag = _trim_tag(_get_tag(plugin, account))
        if not tag:
            BulletinHelper.show_info(L.g("tag_empty_warn"))
            return
        all_groups = _get_group_rows(plugin, account)
        if not all_groups:
            BulletinHelper.show_info(L.g("no_eligible_groups"))
            return
        tag_holder["tag"] = tag
        state["rows"] = []

        def on_apply():
            selected = [rs.did for rs in state["rows"] if rs.cell.isChecked()]
            if not selected:
                BulletinHelper.show_info(L.g("no_eligible_groups"))
                return None
            plugin.log(
                "GroupAutoTag[acc=%d]: bulk apply requested for %d groups" % (int(account), len(selected)))
            threading.Thread(
                target=_run_bulk_apply, args=(plugin, int(account), selected, tag),
                daemon=True, name="GroupAutoTag-bulk").start()
            return True  # закрыть экран

        def on_toggle_all():
            any_unchecked = any(not rs.cell.isChecked() for rs in state["rows"])
            value = bool(any_unchecked)
            for rs in state["rows"]:
                rs.cell.setChecked(value, True)

        _present_group_list(
            plugin,
            L.g("bulk_select_title", len(all_groups)),
            make_rows,
            actions=[
                (L.g("go"), on_apply),
            ],
        )

    run_on_ui_thread(_ui)


def _open_exceptions_manager(plugin, account: int):
    """Экран исключений: все группы из кэша, ползунок вкл/выкл автотега для чата."""

    class RowState:
        __slots__ = ("did", "sw", "chat")

    state = {"rows": []}

    def make_rows(ctx, items, UItem):
        from android.widget import LinearLayout, TextView
        from android.view import Gravity
        from org.telegram.messenger import AndroidUtilities
        from org.telegram.ui.ActionBar import Theme
        from org.telegram.ui.Components import Switch as _Switch

        dp = AndroidUtilities.dp
        _scan_ranks_background(plugin, account)
        exceptions = _get_account_exceptions(plugin, account)
        state["rows"] = []

        card_bg = Theme.createRoundRectDrawable(dp(14), Theme.getColor(Theme.key_windowBackgroundWhite))

        for did, chat in _get_group_rows(plugin, account):
            rs = RowState()
            rs.did = did
            rs.chat = chat
            enabled = did not in exceptions
            has_right = _can_set_own_tag(chat)

            # та же композиция, что в рабочем «Управлении группами»:
            # вертикальная карточка, внутри — горизонтальная шапка
            card = LinearLayout(ctx)
            card.setOrientation(LinearLayout.VERTICAL)
            card.setPadding(dp(12), dp(4), dp(12), dp(4))
            card.setBackground(card_bg)

            head = LinearLayout(ctx)
            head.setOrientation(LinearLayout.HORIZONTAL)
            head.setGravity(Gravity.CENTER_VERTICAL)

            avatar_holder = LinearLayout(ctx)
            avatar_holder.setGravity(Gravity.CENTER_VERTICAL)
            avatar_holder.addView(_make_avatar_view(ctx, int(account), chat))
            head.addView(avatar_holder)

            name_col = LinearLayout(ctx)
            name_col.setOrientation(LinearLayout.VERTICAL)
            lp_col = LinearLayout.LayoutParams(0, -2, 1.0)
            lp_col.leftMargin = dp(14)
            head.addView(name_col, lp_col)

            title = str(getattr(chat, "title", "") or ("ID %d" % did))
            tv = TextView(ctx)
            tv.setText(title)
            tv.setTextSize(16.0)
            tv.setTextColor(Theme.getColor(Theme.key_windowBackgroundWhiteBlackText))
            tv.setSingleLine(True)
            tv.setLayoutParams(LinearLayout.LayoutParams(-1, -2))
            name_col.addView(tv)

            sub = TextView(ctx)
            if not enabled:
                # выключенный ползунок — всегда эта фраза, без подмен на тег/права
                sub_text = L.g("tag_disabled")
                colored = False
            elif not has_right:
                # в группе в целом нельзя ставить свой тег
                sub_text = L.g("no_rights")
                colored = False
            else:
                sub_text, colored = _sub_label_for(plugin, account, did)
            sub.setText(sub_text)
            sub.setTextSize(13.0)
            sub.setTextColor(Theme.getColor(
                Theme.key_windowBackgroundWhiteBlueText if colored else Theme.key_dialogTextGray3))
            sub.setSingleLine(True)
            sub.setLayoutParams(LinearLayout.LayoutParams(-1, -2))
            name_col.addView(sub)

            sw = _Switch(ctx)
            sw.setChecked(bool(enabled), False)
            rs.sw = sw
            # ВАЖНО: у Components.Switch нет своего onMeasure — без явного размера
            # View.onMeasure раздаёт ему всю свободную ширину и схлопывает текст
            lp_sw = LinearLayout.LayoutParams(dp(37), dp(22))
            lp_sw.leftMargin = dp(8)
            head.addView(sw, lp_sw)

            card.addView(head)

            def make_toggle(row_state, target_sub):
                def refresh(ok):
                    if not ok:
                        return
                    text, colored = _sub_label_for(plugin, account, int(row_state.did))
                    target_sub.setText(text)
                    target_sub.setTextColor(Theme.getColor(
                        Theme.key_windowBackgroundWhiteBlueText if colored else Theme.key_dialogTextGray3))

                def on_toggle(v=None):
                    new_enabled = not row_state.sw.isChecked()
                    row_state.sw.setChecked(new_enabled, True)
                    cur_exc = _get_account_exceptions(plugin, account)
                    if new_enabled:
                        cur_exc.discard(int(row_state.did))
                    else:
                        cur_exc.add(int(row_state.did))
                    _save_account_exceptions(plugin, account, cur_exc)

                    if new_enabled:
                        # req1: включили ползунок — сразу ставим тег по умолчанию
                        # (явное действие пользователя, перезапись разрешена)
                        dtag = _trim_tag(_get_tag(plugin, account))
                        if dtag and _can_set_own_tag(row_state.chat):
                            threading.Thread(
                                target=_send_set_rank,
                                args=(plugin, int(account), int(row_state.did), dtag, False),
                                kwargs={"after_ui": refresh},
                                daemon=True).start()
                        else:
                            refresh(True)
                    else:
                        target_sub.setText(L.g("tag_disabled"))
                        target_sub.setTextColor(Theme.getColor(Theme.key_dialogTextGray3))
                return on_toggle

            _set_click_listener(card, make_toggle(rs, sub))
            from android.widget import FrameLayout as _FrameLayout
            wrapper2 = _FrameLayout(ctx)
            wrapper2.setPadding(0, 0, 0, dp(6))
            wrapper2.addView(card, _FrameLayout.LayoutParams(-1, -2))
            items.add(UItem.asCustom(wrapper2))
            spacer = UItem.asSpace(dp(8))
            try:
                spacer.setTransparent(True)
            except Exception:
                pass
            items.add(spacer)

            state["rows"].append(rs)

    def _ui():
        if not _get_group_rows(plugin, account):
            BulletinHelper.show_info(L.g("manage_empty"))
            return
        count_excl = len(_get_account_exceptions(plugin, account))
        title = (L.g("exceptions_list_header", count_excl)
                 if count_excl else L.g("manage_exceptions_btn"))
        _present_group_list(plugin, title, make_rows)

    run_on_ui_thread(_ui)


# ============================================================
# MaxExteraPlugins Shared Author & Channel Subscription Module
# ============================================================
class AuthorChannelHelper:
    CONFIG_URL = "https://raw.githubusercontent.com/MaxExteraPlugins/config/main/links.json"
    GLOBAL_PREFS_NAME = "max_extera_plugins_global"
    HINT_TAG = "mep_sub_hint_cell"

    DEFAULT_LINKS = {
        "channel_username": "MaxExteraPlugins",
        "channel_url": "https://t.me/MaxExteraPlugins",
        "header": {"ru": "MaxExteraPlugins", "en": "MaxExteraPlugins"},
        "buttons": [
            {"title": {"ru": "Канал автора", "en": "Author's Channel"}, "icon": "msg_channel", "url": "https://t.me/MaxExteraPlugins"},
            {"title": {"ru": "Сообщить о баге", "en": "Report a bug"}, "icon": "msg_help", "url": "https://t.me/MaxExteraBot"}
        ]
    }

    _TEXTS = {
        "hint_title": {"ru": "MaxExteraPlugins", "en": "MaxExteraPlugins"},
        "hint_subtitle": {
            "ru": "Вы используете наши плагины — будем рады подписке!",
            "en": "You use our plugins — we'd appreciate your subscription!"
        },
        "settings_channel": {"ru": "Канал автора", "en": "Author's Channel"},
        "settings_bug_report": {"ru": "Сообщить о баге", "en": "Report a bug"}
    }

    @classmethod
    def is_ru(cls) -> bool:
        try:
            from org.telegram.messenger import LocaleController
            lang = str(LocaleController.getInstance().getCurrentLocale().getLanguage() or "").lower()
            return lang in ("ru", "be", "uk", "kk")
        except Exception:
            return True

    @classmethod
    def tr(cls, key: str) -> str:
        entry = cls._TEXTS.get(key, {})
        return entry.get("ru" if cls.is_ru() else "en", entry.get("en", key))

    def __init__(self, plugin, icon_sticker=None):
        self.plugin = plugin
        self.icon_sticker = icon_sticker or getattr(plugin, "__icon__", "MaxExteraPluginsStickers/1")
        self._stopped = False
        self._not_sub_verified = False
        self._recheck_on_resume = False
        self._dialogs_hooks = []

    def _get_global_prefs(self):
        try:
            from org.telegram.messenger import ApplicationLoader
            ctx = ApplicationLoader.applicationContext
            if ctx is not None:
                return ctx.getSharedPreferences(self.GLOBAL_PREFS_NAME, 0)
        except Exception:
            pass
        return None

    def _get_g_bool(self, key: str, default: bool = False) -> bool:
        try:
            prefs = self._get_global_prefs()
            if prefs is not None:
                return bool(prefs.getBoolean(key, default))
        except Exception:
            pass
        return default

    def _set_g_bool(self, key: str, val: bool):
        try:
            prefs = self._get_global_prefs()
            if prefs is not None:
                prefs.edit().putBoolean(key, bool(val)).apply()
        except Exception:
            pass

    def _get_g_long(self, key: str, default: int = 0) -> int:
        try:
            prefs = self._get_global_prefs()
            if prefs is not None:
                return int(prefs.getLong(key, int(default)))
        except Exception:
            pass
        return int(default)

    def _set_g_long(self, key: str, val: int):
        try:
            prefs = self._get_global_prefs()
            if prefs is not None:
                prefs.edit().putLong(key, int(val)).apply()
        except Exception:
            pass

    def _get_g_str(self, key: str, default=None):
        try:
            prefs = self._get_global_prefs()
            if prefs is not None:
                return prefs.getString(key, default)
        except Exception:
            pass
        return default

    def _set_g_str(self, key: str, val: str):
        try:
            prefs = self._get_global_prefs()
            if prefs is not None:
                prefs.edit().putString(key, str(val)).apply()
        except Exception:
            pass

    def _is_globally_dismissed(self) -> bool:
        if self._get_g_bool("sub_card_dismissed", False):
            return True
        try:
            if bool(self.plugin.get_setting("never_show_sub_prompt", False)):
                self._set_g_bool("sub_card_dismissed", True)
                return True
        except Exception:
            pass
        return False

    def _is_globally_subscribed(self) -> bool:
        if self._get_g_bool("sub_was_subscribed", False):
            return True
        try:
            if bool(self.plugin.get_setting("was_subscribed", False)):
                self._set_g_bool("sub_was_subscribed", True)
                return True
        except Exception:
            pass
        return False

    def on_load(self):
        self._stopped = False
        self._not_sub_verified = False
        self._recheck_on_resume = False
        self._load_remote_links_async()
        if not self._is_globally_dismissed() and not self._is_globally_subscribed():
            self._install_dialogs_hooks()
            self._check_initial_subscription_flow()

    def on_event(self, event_type):
        try:
            if self._stopped or not self._recheck_on_resume:
                return
            if self._is_globally_dismissed() or self._is_globally_subscribed():
                self._recheck_on_resume = False
                self._hide_hint_now()
                return
            name = str(event_type).upper()
            if name.endswith("START") or name.endswith("RESUME"):
                self._recheck_on_resume = False
                def _bg_check():
                    try:
                        if self._stopped:
                            return
                        if self.is_subscribed():
                            self._set_g_bool("sub_was_subscribed", True)
                            try:
                                self.plugin.set_setting("was_subscribed", True)
                            except Exception:
                                pass
                            self._not_sub_verified = False
                            self._hide_hint_now()
                    except Exception:
                        pass
                from client_utils import run_on_queue, EXTERNAL_NETWORK_QUEUE
                run_on_queue(_bg_check, EXTERNAL_NETWORK_QUEUE)
        except Exception:
            pass

    def on_unload(self):
        self._stopped = True
        self._unhook_dialogs()

    def is_allowed(self) -> bool:
        return True

    def _get_links(self) -> dict:
        import json
        raw = self._get_g_str("remote_links_cache", None)
        if not raw:
            raw = self.plugin.get_setting("remote_links_cache", None)
        if raw:
            try:
                data = json.loads(str(raw))
                if isinstance(data, dict):
                    return data
            except Exception:
                pass
        return self.DEFAULT_LINKS

    def _load_remote_links_async(self):
        def worker():
            try:
                if self._stopped:
                    return
                import time, urllib.request, json
                now = int(time.time())
                last_ts = self._get_g_long("remote_links_cache_ts", 0)
                if not last_ts:
                    last_ts = int(self.plugin.get_setting("remote_links_cache_ts", 0) or 0)
                cached = self._get_g_str("remote_links_cache", None) or self.plugin.get_setting("remote_links_cache", None)
                if now - last_ts < 21600 and cached:
                    cid = self._get_g_long("resolved_channel_id", 0) or int(self.plugin.get_setting("resolved_channel_id", 0) or 0)
                    if not cid:
                        links = self._get_links()
                        self._resolve_channel_in_telegram(links.get("channel_username", "MaxExteraPlugins"))
                    return
                req = urllib.request.Request(self.CONFIG_URL, headers={"User-Agent": "MaxExteraPlugins"})
                with urllib.request.urlopen(req, timeout=4) as resp:
                    if resp.status == 200 and not self._stopped:
                        data = json.loads(resp.read().decode("utf-8"))
                        if isinstance(data, dict):
                            raw_str = json.dumps(data)
                            self._set_g_str("remote_links_cache", raw_str)
                            self._set_g_long("remote_links_cache_ts", now)
                            try:
                                self.plugin.set_setting("remote_links_cache", raw_str)
                                self.plugin.set_setting("remote_links_cache_ts", now)
                            except Exception:
                                pass
                            self._resolve_channel_in_telegram(data.get("channel_username", "MaxExteraPlugins"))
            except Exception:
                pass
        from client_utils import run_on_queue, EXTERNAL_NETWORK_QUEUE
        run_on_queue(worker, EXTERNAL_NETWORK_QUEUE)

    def _open_url(self, url: str, view=None):
        try:
            from org.telegram.messenger.browser import Browser
            from org.telegram.messenger import ApplicationLoader
            from client_utils import get_last_fragment
            ctx = None
            if view is not None:
                ctx = view.getContext()
            if ctx is None:
                frag = get_last_fragment()
                if frag is not None:
                    ctx = frag.getParentActivity()
            if ctx is None:
                ctx = ApplicationLoader.applicationContext
            Browser.openUrl(ctx, url)
        except Exception:
            pass

    def _resolve_channel_in_telegram(self, username: str):
        try:
            from org.telegram.messenger import UserConfig, MessagesController
            from org.telegram.tgnet import TLRPC, ConnectionsManager
            from client_utils import RequestCallback
            clean_user = str(username or "").lstrip("@")
            if not clean_user:
                return
            acc = int(UserConfig.selectedAccount)
            mc = MessagesController.getInstance(acc)
            if not mc:
                return
            req = TLRPC.TL_contacts_resolveUsername()
            req.username = clean_user
            helper_ref = self
            def _on_resolved(response, error):
                try:
                    if helper_ref._stopped or error is not None or response is None:
                        return
                    chats = getattr(response, "chats", None)
                    if chats is not None and chats.size() > 0:
                        try:
                            MessagesController.getInstance(acc).putChats(chats, False)
                        except Exception:
                            pass
                        c = chats.get(0)
                        cid = int(getattr(c, "id", 0) or 0)
                        if cid > 0:
                            helper_ref._set_g_long("resolved_channel_id", cid)
                            try:
                                helper_ref.plugin.set_setting("resolved_channel_id", cid)
                            except Exception:
                                pass
                except Exception:
                    pass
            ConnectionsManager.getInstance(acc).sendRequest(req, RequestCallback(_on_resolved, acc))
        except Exception:
            pass

    def is_subscribed(self) -> bool:
        try:
            from org.telegram.messenger import UserConfig, MessagesController, MessagesStorage
            from java.lang import Long as JLong
            links = self._get_links()
            target = str(links.get("channel_username", "MaxExteraPlugins") or "MaxExteraPlugins").lower().lstrip("@")
            saved_cid = self._get_g_long("resolved_channel_id", 0) or int(self.plugin.get_setting("resolved_channel_id", 0) or 0)

            for acc in range(UserConfig.MAX_ACCOUNT_COUNT):
                try:
                    uconf = UserConfig.getInstance(acc)
                    if not uconf.isClientActivated():
                        continue

                    mc = MessagesController.getInstance(acc)
                    storage = MessagesStorage.getInstance(acc)

                    # 1. In-memory check by resolved_channel_id
                    if saved_cid and mc is not None:
                        try:
                            c = mc.getChat(JLong(saved_cid))
                            if c is not None:
                                left = bool(getattr(c, "left", True))
                                kicked = bool(getattr(c, "kicked", False))
                                if not left and not kicked:
                                    return True
                        except Exception:
                            pass

                    # 2. In-memory check by username
                    if mc is not None:
                        try:
                            chat = mc.getUserOrChat(target)
                            if chat is not None:
                                cid = int(getattr(chat, "id", 0) or 0)
                                if cid and not saved_cid:
                                    saved_cid = cid
                                    self._set_g_long("resolved_channel_id", cid)
                                    try:
                                        self.plugin.set_setting("resolved_channel_id", cid)
                                    except Exception:
                                        pass
                                left = bool(getattr(chat, "left", True))
                                kicked = bool(getattr(chat, "kicked", False))
                                if not left and not kicked:
                                    return True
                        except Exception:
                            pass

                    # 3. In-memory dialogs check
                    if mc is not None:
                        try:
                            dialog_lists = []
                            d_chan = getattr(mc, "dialogsChannelsOnly", None)
                            if d_chan is not None and d_chan.size() > 0:
                                dialog_lists.append(d_chan)
                            d_all = mc.getAllDialogs() if hasattr(mc, "getAllDialogs") else getattr(mc, "allDialogs", None)
                            if d_all is not None and d_all.size() > 0:
                                dialog_lists.append(d_all)

                            for d_list in dialog_lists:
                                limit = min(d_list.size(), 300)
                                for i in range(limit):
                                    d = d_list.get(i)
                                    did = getattr(d, "id", 0)
                                    if did < 0:
                                        cid = -did
                                        if saved_cid and cid == saved_cid:
                                            c = mc.getChat(JLong(cid))
                                            if c is not None:
                                                left = bool(getattr(c, "left", True))
                                                kicked = bool(getattr(c, "kicked", False))
                                                if not left and not kicked:
                                                    return True
                                        else:
                                            c = mc.getChat(JLong(cid))
                                            if c is not None:
                                                uname = str(getattr(c, "username", "") or "").lower()
                                                if uname == target:
                                                    if not saved_cid:
                                                        saved_cid = cid
                                                        self._set_g_long("resolved_channel_id", cid)
                                                        try:
                                                            self.plugin.set_setting("resolved_channel_id", cid)
                                                        except Exception:
                                                            pass
                                                    left = bool(getattr(c, "left", True))
                                                    kicked = bool(getattr(c, "kicked", False))
                                                    if not left and not kicked:
                                                        return True
                        except Exception:
                            pass

                    # 4. Storage check (SQLite on disk)
                    if storage is not None and saved_cid:
                        try:
                            if storage.containsLocalDialog(JLong(-saved_cid)):
                                c_sync = storage.getChatSync(JLong(saved_cid))
                                if c_sync is not None:
                                    left = bool(getattr(c_sync, "left", True))
                                    kicked = bool(getattr(c_sync, "kicked", False))
                                    if not left and not kicked:
                                        return True
                                else:
                                    return True
                        except Exception:
                            pass

                        try:
                            db = storage.getDatabase()
                            if db is not None:
                                cur = db.queryFinalized("SELECT did FROM dialogs WHERE did = ?", [JLong(-saved_cid)])
                                if cur is not None:
                                    has_row = bool(cur.next())
                                    cur.dispose()
                                    if has_row:
                                        return True
                        except Exception:
                            pass
                except Exception:
                    pass
        except Exception:
            pass
        return False

    def _build_author_items(self):
        from ui.settings import Header, Text
        links = self._get_links()
        buttons_config = links.get("buttons")

        author_items = []
        if isinstance(buttons_config, list):
            for btn in buttons_config:
                if not isinstance(btn, dict):
                    continue
                raw_url = btn.get("url")
                if isinstance(raw_url, dict):
                    keys = [
                        getattr(self.plugin, "id", None),
                        globals().get("__id__", None),
                        globals().get("__name__", None),
                        self.plugin.__class__.__name__
                    ]
                    keys += [k.lower() for k in keys if isinstance(k, str)]
                    resolved_url = ""
                    for k in keys:
                        if k and k in raw_url:
                            resolved_url = str(raw_url[k] or "").strip()
                            if resolved_url:
                                break
                    url = resolved_url
                elif isinstance(raw_url, str):
                    url = raw_url.strip()
                else:
                    url = ""

                if not url:
                    continue

                title_data = btn.get("title")
                if isinstance(title_data, dict):
                    title = title_data.get("ru" if self.is_ru() else "en") or title_data.get("en") or title_data.get("ru") or ""
                elif isinstance(title_data, str) and title_data:
                    title = title_data
                else:
                    title = btn.get("title_ru" if self.is_ru() else "title_en") or btn.get("title_ru") or btn.get("title_en") or ""

                if not title:
                    continue
                icon = str(btn.get("icon") or "msg_channel").strip()

                def make_click(u):
                    return lambda v=None: self._open_url(u, v)

                author_items.append(Text(text=title, icon=icon, on_click=make_click(url)))
        else:
            for k, text_key, icon_name in [
                ("channel_url", "settings_channel", "msg_channel"),
                ("bug_report_url", "settings_bug_report", "msg_help")
            ]:
                u = str(links.get(k) or "").strip()
                if u:
                    author_items.append(Text(text=self.tr(text_key), icon=icon_name, on_click=lambda v=None, target_u=u: self._open_url(target_u, v)))

        hdr = links.get("header") or "MaxExteraPlugins"
        if isinstance(hdr, dict):
            hdr_text = hdr.get("ru" if self.is_ru() else "en") or hdr.get("ru") or hdr.get("en") or "MaxExteraPlugins"
        else:
            hdr_text = str(hdr)
        return hdr_text, author_items

    def append_settings(self, original_items=None) -> list:
        from ui.settings import Header, Divider

        if original_items and any(getattr(x, "text", "") == "MaxExteraPlugins" for x in original_items if type(x).__name__ == "Header"):
            return original_items

        hdr_text, author_items = self._build_author_items()
        res = list(original_items) if original_items else []
        if author_items:
            if res and type(res[-1]).__name__ != "Divider":
                res.append(Divider())
            res.append(Header(text=hdr_text))
            res.extend(author_items)
        return res

    def prepend_settings(self, original_items=None) -> list:
        return self.append_settings(original_items)

    def _is_main_dialogs_screen(self, fragment) -> bool:
        try:
            if fragment is None:
                return False
            if str(fragment.getClass().getName()) != "org.telegram.ui.DialogsActivity":
                return False
            from hook_utils import get_private_field
            try:
                fid = get_private_field(fragment, "folderId")
                if fid is not None and int(fid) != 0:
                    return False
            except Exception:
                pass
            try:
                only_sel = get_private_field(fragment, "onlySelect")
                if bool(only_sel):
                    return False
            except Exception:
                pass
            return True
        except Exception:
            return False

    def _get_current_dialogs_fragment(self):
        try:
            from java import jclass
            LaunchActivity = jclass("org.telegram.ui.LaunchActivity")
            if hasattr(LaunchActivity, "getLastFragmentIncludeMainTabs"):
                f = LaunchActivity.getLastFragmentIncludeMainTabs()
                if f is not None and self._is_main_dialogs_screen(f):
                    return f
        except Exception:
            pass
        try:
            from client_utils import get_last_fragment
            f = get_last_fragment()
            if f is not None and self._is_main_dialogs_screen(f):
                return f
        except Exception:
            pass
        return None

    def _install_dialogs_hooks(self):
        if self._dialogs_hooks:
            return
        try:
            from hook_utils import find_class
            from base_plugin import MethodHook
            hook_all = getattr(self.plugin, "hook_all_methods", None)
            if hook_all is None:
                return
            dialogs_clazz = find_class("org.telegram.ui.DialogsActivity")
            if dialogs_clazz is None:
                return
            helper_ref = self

            class _MepDialogsHook(MethodHook):
                def after_hooked_method(self, param):
                    try:
                        if helper_ref._stopped or not helper_ref._not_sub_verified:
                            return
                        if helper_ref._is_globally_dismissed() or helper_ref._is_globally_subscribed():
                            helper_ref._hide_hint_on_fragment(param.thisObject)
                            return
                        helper_ref._show_hint_on_fragment(param.thisObject)
                    except Exception:
                        pass

            h_cls = _MepDialogsHook()
            for mname in ("onResume", "onBecomeFullyVisible"):
                try:
                    uh = hook_all(dialogs_clazz, mname, h_cls)
                    if uh is not None:
                        if isinstance(uh, (list, tuple, set)):
                            self._dialogs_hooks.extend([h for h in uh if h is not None])
                        else:
                            self._dialogs_hooks.append(uh)
                except Exception:
                    pass
        except Exception:
            pass

    def _unhook_dialogs(self):
        unhook = getattr(self.plugin, "unhook_method", None)
        if unhook is not None:
            for h in self._dialogs_hooks:
                try:
                    unhook(h)
                except Exception:
                    pass
        self._dialogs_hooks = []

    def _dismiss_hint_forever(self, top_panel, cell):
        self._set_g_bool("sub_card_dismissed", True)
        self._not_sub_verified = False
        self._recheck_on_resume = False
        self._unhook_dialogs()
        try:
            from android.view import View
            if top_panel is not None and cell is not None:
                if hasattr(top_panel, "setViewVisible"):
                    top_panel.setViewVisible(cell, False)
                else:
                    cell.setVisibility(View.GONE)
        except Exception:
            pass

    def _hide_hint_on_fragment(self, fragment):
        try:
            if fragment is None:
                return
            from hook_utils import get_private_field
            from android.view import View
            top_panel = get_private_field(fragment, "topPanelLayout")
            if top_panel is None:
                return
            cell = top_panel.findViewWithTag(self.HINT_TAG)
            if cell is not None:
                if hasattr(top_panel, "setViewVisible"):
                    top_panel.setViewVisible(cell, False)
                else:
                    cell.setVisibility(View.GONE)
        except Exception:
            pass

    def _hide_hint_now(self):
        def _ui():
            try:
                self._hide_hint_on_fragment(self._get_current_dialogs_fragment())
            except Exception:
                pass
        try:
            from android_utils import run_on_ui_thread
            run_on_ui_thread(_ui)
        except Exception:
            pass

    def _show_hint_on_fragment(self, fragment):
        try:
            if self._stopped or not self._is_main_dialogs_screen(fragment):
                return
            if self._is_globally_dismissed() or self._is_globally_subscribed():
                self._hide_hint_on_fragment(fragment)
                return
            from hook_utils import get_private_field
            from android.view import View
            top_panel = get_private_field(fragment, "topPanelLayout")
            if top_panel is None:
                return

            cell = None
            try:
                cell = top_panel.findViewWithTag(self.HINT_TAG)
            except Exception:
                cell = None

            if cell is not None:
                try:
                    if cell.getVisibility() == View.VISIBLE:
                        return
                except Exception:
                    pass

            if cell is None:
                from hook_utils import find_class
                from android_utils import OnClickListener
                hint_cls = find_class("org.telegram.ui.Cells.DialogsHintCell")
                if hint_cls is None:
                    return
                ctx = top_panel.getContext()
                if ctx is None:
                    return
                cell = hint_cls(ctx)
                try:
                    cell.setTag(self.HINT_TAG)
                except Exception:
                    pass
                try:
                    from org.telegram.ui.ActionBar import Theme
                    cell.setBackground(Theme.getSelectorDrawable(False))
                except Exception:
                    pass
                top_panel.addView(cell)

            title = self.tr("hint_title")
            sub = self.tr("hint_subtitle")
            try:
                cell.setText(title, sub, False, False)
            except Exception:
                try:
                    cell.setText(title, sub)
                except Exception:
                    pass

            from android_utils import OnClickListener
            links = self._get_links()
            url = str(links.get("channel_url") or "https://t.me/MaxExteraPlugins")

            def _on_click(v):
                self._recheck_on_resume = True
                self._open_url(url, v)

            def _on_close(v):
                self._dismiss_hint_forever(top_panel, cell)

            cell.setOnClickListener(OnClickListener(_on_click))
            try:
                cell.setOnCloseListener(OnClickListener(_on_close))
            except Exception:
                pass
            try:
                cell.updateColors()
            except Exception:
                pass
            try:
                if hasattr(top_panel, "setViewVisible"):
                    top_panel.setViewVisible(cell, True)
                else:
                    cell.setVisibility(View.VISIBLE)
            except Exception:
                pass
        except Exception:
            pass

    def _check_initial_subscription_flow(self):
        def flow():
            try:
                if self._stopped or self._is_globally_dismissed() or self._is_globally_subscribed():
                    return
                if self.is_subscribed():
                    self._set_g_bool("sub_was_subscribed", True)
                    try:
                        self.plugin.set_setting("was_subscribed", True)
                    except Exception:
                        pass
                    self._unhook_dialogs()
                    return
                if self._stopped or self._is_globally_dismissed():
                    return
                self._not_sub_verified = True
                def _ui():
                    try:
                        if self._stopped or self._is_globally_dismissed() or self._is_globally_subscribed():
                            return
                        frag = self._get_current_dialogs_fragment()
                        if frag is not None:
                            self._show_hint_on_fragment(frag)
                    except Exception:
                        pass
                from android_utils import run_on_ui_thread
                run_on_ui_thread(_ui)
            except Exception:
                pass
        from client_utils import run_on_queue, EXTERNAL_NETWORK_QUEUE
        run_on_queue(flow, EXTERNAL_NETWORK_QUEUE, 1500)



class GroupAutoTagPlugin(BasePlugin):

    def on_plugin_load(self):
        global _plugin_ref
        if getattr(self, "_load_started", False):
            # защита от повторной инициализации движком
            self.log("GroupAutoTag: on_plugin_load repeated, skipping")
            return
        self._load_started = True
        self._pending_joins = set()
        _plugin_ref = self

        self._author_helper = AuthorChannelHelper(self, icon_sticker=__icon__)
        self._author_helper.on_load()

        # Хуки только на 2 редких пользовательских действиях (вступление в группу).
        # Никаких heavy-категорий: pre/post на join-запросы вызываются единожды
        # при явном действии пользователя.
        for h in JOIN_REQS:
            try:
                self.add_hook(h)
            except Exception as e:
                self.log("GroupAutoTag: hook %s failed: %s" % (h, repr(e)))
        _ensure_fragment_sweeper()
        self.log("GroupAutoTag: plugin loaded")

    def on_app_event(self, event_type):
        if hasattr(self, "_author_helper"):
            self._author_helper.on_event(event_type)

    def on_plugin_unload(self):
        if hasattr(self, "_author_helper"):
            self._author_helper.on_unload()
        # закрытые экраны списков не должны переживать выгрузку плагина
        try:
            run_on_ui_thread(_purge_live_list_frags)
        except Exception:
            pass
        global _plugin_ref
        _plugin_ref = None
        self._load_started = False

    def post_request_hook(self, request_name, account, response, error):
        # быстрый выход первым условием
        if request_name not in JOIN_REQS:
            return
        try:
            if error is not None or response is None:
                return
            acc = int(account)
            if not bool(_get_account_setting(self, KEY_AUTO_ENABLED, acc, False)):
                return
            tag = _trim_tag(_get_tag(self, acc))
            if not tag:
                return

            did = 0
            chats = getattr(response, "chats", None)
            if chats is not None:
                n = chats.size()
                for i in range(n):
                    c = chats.get(i)
                    cid = int(getattr(c, "id", 0) or 0)
                    if cid:
                        did = -cid
                        break
            if did == 0:
                return
            if did in self._pending_joins:
                return
            self._pending_joins.add(did)

            # небольшой хвост: дать хосту обработать апдейты о нашем участии
            def delayed():
                try:
                    _try_apply_single(self, acc, did)
                finally:
                    self._pending_joins.discard(did)
            run_on_ui_thread(delayed, 3000)
        except Exception as e:
            self.log("GroupAutoTag: post_request_hook exception: %s" % repr(e))

    def create_settings(self):
        try:
            items = self._inner_create_settings()
        except Exception:
            items = []
        if hasattr(self, "_author_helper"):
            return self._author_helper.append_settings(items)
        return items

    def _inner_create_settings(self):
        me = self
        acc = int(UserConfig.selectedAccount)

        try:
            uc = UserConfig.getInstance(acc)
            user = uc.getCurrentUser()
            acc_title = "?"
            if user is not None:
                name = ("%s %s" % (getattr(user, "first_name", "") or "",
                                   getattr(user, "last_name", "") or "")).strip()
                acc_title = name or ("@" + str(getattr(user, "username", "") or "")) or ("ID %d" % acc)
        except Exception:
            acc_title = "Account %d" % (acc + 1)

        exceptions = _get_account_exceptions(me, acc)
        current_tag = _trim_tag(_get_tag(me, acc))

        def on_edit_default_tag(*args):
            run_on_ui_thread(lambda: _show_default_tag_dialog(me, acc))

        return [
            Header(text=L.g("current_account", acc_title)),
            Divider(),
            Header(text=L.g("cat_automation_header")),
            Text(
                text=L.g("btn_default_tag"),
                subtext=(current_tag if current_tag else L.g("no_tag_set")),
                icon="msg_edit",
                on_click=on_edit_default_tag,
            ),
            Switch(
                key=_acc_key(KEY_AUTO_ENABLED, acc),
                text=L.g("switch_join"),
                default=bool(_get_account_setting(me, KEY_AUTO_ENABLED, acc, False)),
                subtext=L.g("switch_join_sub"),
            ),
            Text(
                text=L.g("btn_apply_all"),
                subtext=L.g("btn_apply_all_sub"),
                icon="msg_forward",
                on_click=lambda *args: _open_bulk_select(me, acc),
            ),
            Divider(),
            Header(text=L.g("cat_tags_header")),
            Text(
                text=L.g("btn_manage_groups"),
                subtext=L.g("btn_manage_groups_sub"),
                icon="msg_groups",
                on_click=lambda *args: _open_tags_manager(me, acc),
            ),
            Text(
                text=L.g("manage_exceptions_btn"),
                subtext=L.g("exceptions_sub", len(exceptions)),
                icon="msg_block2",
                on_click=lambda *args: _open_exceptions_manager(me, acc),
            ),
            Divider(),
        ]


GroupAutoTag = GroupAutoTagPlugin

# __DEX_BEGIN__
_DEX_PAYLOAD = ""
# __DEX_END__
