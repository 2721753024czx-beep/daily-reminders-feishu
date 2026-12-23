"""Build an unsigned iPhone shortcut without including any credentials."""

import argparse
import plistlib
import re
import uuid
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

TOKEN_PLACEHOLDER = "请填入飞书多维表格授权码"
RECORD_NOTE = "飞书记录："
COMPLETED_FIELD = "已完成"
IMPORT_FIELD = "苹果导入"


def action(name, **params):
    return {
        "WFWorkflowActionIdentifier": f"is.workflow.actions.{name}",
        "WFWorkflowActionParameters": params,
    }


def output_action(name, output_name, **params):
    return action(name, UUID=str(uuid.uuid4()).upper(), CustomOutputName=output_name, **params)


def output_ref(source, as_text=False):
    params = source["WFWorkflowActionParameters"]
    ref = {
        "Type": "ActionOutput",
        "OutputUUID": params["UUID"],
        "OutputName": params["CustomOutputName"],
    }
    if as_text:
        ref["Aggrandizements"] = [{
            "Type": "WFCoercionVariableAggrandizement",
            "CoercionItemClass": "WFStringContentItem",
        }]
    return ref


def attachment(source, as_text=False):
    return {"WFSerializationType": "WFTextTokenAttachment", "Value": output_ref(source, as_text)}


def token_text(prefix="", source=None):
    value = {"string": prefix}
    if source is not None:
        position = len(prefix.encode("utf-16-le")) // 2
        value["string"] += "\uFFFC"
        value["attachmentsByRange"] = {f"{{{position}, 1}}": output_ref(source)}
    return {"WFSerializationType": "WFTextTokenString", "Value": value}


def item(key, value, item_type=0):
    return {"WFItemType": item_type, "WFKey": token_text(key), "WFValue": value}


def dictionary(*items):
    return {
        "WFSerializationType": "WFDictionaryFieldValue",
        "Value": {"WFDictionaryFieldValueItems": list(items)},
    }


def condition(source, when_true, otherwise=(), *, matches=None, contains=None):
    group = str(uuid.uuid4()).upper()
    comparison = {"WFCondition": 101} if matches is None else {
        "WFCondition": 4,
        "WFConditionalActionString": matches,
    }
    if contains is not None:
        comparison = {"WFCondition": 99, "WFConditionalActionString": contains}
    return [
        action("conditional", GroupingIdentifier=group, WFControlFlowMode=0,
               WFInput={"Type": "Variable", "Variable": attachment(source, as_text=True)},
               **comparison),
        *when_true,
        action("conditional", GroupingIdentifier=group, WFControlFlowMode=1),
        *otherwise,
        action("conditional", GroupingIdentifier=group, WFControlFlowMode=2),
    ]


def value(source, key, name=None):
    return output_action("getvalueforkey", name or key, WFInput=attachment(source),
                         WFGetDictionaryValueType="Value", WFDictionaryKey=key)


def request(name, credential, url, method, payload=None):
    params = {}
    if payload is not None:
        params = {"WFHTTPBodyType": "JSON", "WFJSONValues": payload}
    return output_action("downloadurl", name, WFURL=url, WFHTTPMethod=method,
                         WFHTTPHeaders=dictionary(item("Authorization", token_text("Bearer ", credential))),
                         **params)


def record_fields(*fields):
    nested = {"WFSerializationType": "WFDictionaryFieldValue", "Value": dictionary(*fields)}
    return dictionary(item("fields", nested, item_type=1))


def create_actions(credential, endpoint):
    title = output_action("ask", "任务标题", WFInputType="Text", WFAskActionPrompt="要做什么？")
    due = output_action("ask", "提醒时间", WFInputType="Date and Time", WFAskActionPrompt="什么时候提醒？")
    epoch = output_action("date", "Unix 起点", WFDateActionMode="Specified Date",
                          WFDateActionDate="1970-01-01T00:00:00Z")
    reminder = output_action("addnewreminder", "苹果提醒", WFCalendarItemTitle=token_text(source=title),
                      WFAlertEnabled="Alert", WFAlertCondition="At Time",
                      WFAlertCustomTime=token_text(source=due))
    seconds = output_action("gettimebetweendates", "截止秒数",
                            WFTimeUntilFromDate=token_text(source=epoch),
                            WFInput=token_text(source=due), WFTimeUntilUnit="Seconds")
    millis = output_action("math", "截止毫秒", WFInput=attachment(seconds),
                           WFMathOperation="×", WFMathOperand=1000)
    payload = record_fields(
        item("任务标题", token_text(source=title)),
        item("截止时间", token_text(source=millis), item_type=3),
    )
    post = request("飞书响应", credential, join_text(endpoint), "POST", payload)
    result = value(post, "code", "飞书返回码")
    data = value(post, "data")
    record = value(data, "record")
    record_id = value(record, "record_id", "飞书记录 ID")
    success = [
        data, record, record_id,
        action("setters.reminders", Mode="Set", WFInput=attachment(reminder),
               WFContentItemPropertyName="Notes",
               WFReminderContentItemNotes=token_text(RECORD_NOTE, record_id)),
        action("showresult", Text="苹果提醒已创建，任务已提交到飞书收件箱。"),
    ]

    message = value(post, "msg", "飞书错误说明")
    return [
        title,
        *condition(title, [action("showresult", Text="请输入任务标题。"), action("exit")]),
        due,
        epoch,
        seconds,
        millis,
        reminder,
        post,
        result,
        *condition(result, success,
                   [message, action("showresult", Text=join_text(
                       "苹果提醒已创建，请勿重复新增。飞书写入失败 ", result, " ", message,
                       "。请检查副本写入权限、任务标题和截止时间字段。"))],
                   matches="0"),
    ]



def workflow(name, actions, questions=()):
    return {
        "WFWorkflowName": name,
        "WFWorkflowClientVersion": "4018.0.4",
        "WFWorkflowMinimumClientVersion": 900,
        "WFWorkflowMinimumClientVersionString": "900",
        "WFWorkflowIcon": {"WFWorkflowIconStartColor": 1440408063, "WFWorkflowIconGlyphNumber": 59511},
        "WFWorkflowActions": actions,
        "WFWorkflowHasOutputFallback": False,
        "WFWorkflowOutputContentItemClasses": [],
        "WFWorkflowInputContentItemClasses": [],
        "WFWorkflowImportQuestions": [{
            "ActionIndex": actions.index(source),
            "Category": "Parameter",
            "ParameterKey": "WFTextActionText",
            "Text": prompt,
            "DefaultValue": source["WFWorkflowActionParameters"]["WFTextActionText"],
        } for source, prompt in questions],
        "WFWorkflowTypes": [],
        "WFQuickActionSurfaces": [],
        "WFWorkflowHasShortcutInputVariables": False,
    }


def find_reminders(completed):
    return output_action(
        "filter.reminders", "已完成的关联提醒" if completed else "未完成的关联提醒",
        WFContentItemInputParameter="Library",
        WFContentItemFilter={
            "WFSerializationType": "WFContentPredicateTableTemplate",
            "Value": {
                "WFActionParameterFilterPrefix": 1,
                "WFContentPredicateBoundedDate": False,
                "WFActionParameterFilterTemplates": [
                    {"Property": "Notes", "Operator": 99, "Removable": True,
                     "Values": {"String": token_text(RECORD_NOTE)}},
                    {"Property": "Is Completed", "Operator": 4, "Removable": True,
                     "Values": {"Bool": completed}},
                ],
            },
        },
    )


def sync_reminders(credential, endpoint, completed):
    reminders = find_reminders(completed)
    group = str(uuid.uuid4()).upper()
    repeat_item = {"WFSerializationType": "WFTextTokenAttachment",
                   "Value": {"Type": "Variable", "VariableName": "Repeat Item"}}
    notes = output_action("properties.reminders", "提醒备注", WFInput=repeat_item,
                          WFContentItemPropertyName="Notes")
    ids = output_action("text.match", "飞书记录 ID", text=token_text(source=notes),
                        WFMatchTextPattern=r"(?m)(?<=^飞书记录：)rec[A-Za-z0-9]+(?=$)")
    count = output_action("count", "匹配数", Input=attachment(ids), WFCountType="Items")
    url = join_text(endpoint, "/", ids)
    response = request("飞书记录响应", credential, url, "GET")
    code = value(response, "code", "读取返回码")
    data = value(response, "data")
    record = value(data, "record")
    fields = value(record, "fields")
    keys = output_action("getvalueforkey", "飞书字段名", WFInput=attachment(fields),
                         WFGetDictionaryValueType="All Keys")
    checkbox = value(fields, COMPLETED_FIELD, "飞书完成状态")
    checked = output_action("text.match", "飞书已勾选", text=token_text(source=checkbox),
                            WFMatchTextPattern=r"(?i)^\s*(true|1|yes|是)\s*$")

    if completed:
        checked_payload = record_fields(item(
            COMPLETED_FIELD,
            {"WFSerializationType": "WFNumberSubstitutableState", "Value": True},
            item_type=4,
        ))
        def mark_done():
            update = request("写入完成状态", credential, url, "PUT", checked_payload)
            update_code = value(update, "code", "写入返回码")
            return [update, update_code, *condition(
                update_code, [], [action("showresult", Text=token_text("飞书写入失败，返回码 ", update_code)),
                                  action("exit")], matches="0")]

        reconcile = condition(keys, [checkbox, checked, *condition(checked, mark_done())],
                              mark_done(), contains=COMPLETED_FIELD)
    else:
        mark_done = action("setters.reminders", Mode="Set", WFInput=repeat_item,
                           WFContentItemPropertyName="Is Completed", WFReminderContentItemIsCompleted=True)
        reconcile = condition(keys, [checkbox, checked, *condition(checked, [], [mark_done])],
                              contains=COMPLETED_FIELD)

    return [
        reminders,
        action("repeat.each", GroupingIdentifier=group, WFControlFlowMode=0, WFInput=attachment(reminders)),
        notes, ids, count,
        *condition(count, [response, code, *condition(code, [data, record, fields, keys, *reconcile],
                    matches="0")], matches="1"),
        action("repeat.each", GroupingIdentifier=group, WFControlFlowMode=2),
    ]


def sync_actions(credential, endpoint):
    return [
        *import_reminders(credential, endpoint),
        *sync_reminders(credential, endpoint, False),
        *sync_reminders(credential, endpoint, True),
    ]



def import_reminders(credential, endpoint):
    query = urlencode({
        "page_size": 100,
        "filter": f'CurrentValue.[{IMPORT_FIELD}]="待导入"',
    })
    response = request("待导入记录响应", credential, join_text(endpoint, "?", query), "GET")
    code = value(response, "code", "查询返回码")
    data = value(response, "data")
    total = value(data, "total", "待导入数量")
    records = value(data, "items", "待导入任务")
    group = str(uuid.uuid4()).upper()
    repeat_item = {"WFSerializationType": "WFTextTokenAttachment",
                   "Value": {"Type": "Variable", "VariableName": "Repeat Item"}}
    fields = output_action("getvalueforkey", "任务字段", WFInput=repeat_item,
                           WFGetDictionaryValueType="Value", WFDictionaryKey="fields")
    record_id = output_action("getvalueforkey", "飞书记录 ID", WFInput=repeat_item,
                              WFGetDictionaryValueType="Value", WFDictionaryKey="record_id")
    keys = output_action("getvalueforkey", "任务字段名", WFInput=attachment(fields),
                         WFGetDictionaryValueType="All Keys")
    title = value(fields, "任务标题")
    millis = value(fields, "截止时间")
    linked = output_action(
        "filter.reminders", "对应的苹果提醒", WFContentItemInputParameter="Library",
        WFContentItemLimitEnabled=True, WFContentItemLimitNumber=1,
        WFContentItemFilter={
            "WFSerializationType": "WFContentPredicateTableTemplate",
            "Value": {
                "WFActionParameterFilterPrefix": 1,
                "WFContentPredicateBoundedDate": False,
                "WFActionParameterFilterTemplates": [
                    {"Property": "Notes", "Operator": 4, "Removable": True,
                     "Values": {"String": token_text(RECORD_NOTE, record_id)}},
                ],
            },
        },
    )
    linked_count = output_action("count", "已有提醒数", Input=attachment(linked), WFCountType="Items")
    seconds = output_action("math", "Unix 秒数", WFInput=attachment(millis),
                            WFMathOperation="÷", WFMathOperand=1000)
    epoch = output_action("date", "Unix 起点", WFDateActionMode="Specified Date",
                          WFDateActionDate="1970-01-01T00:00:00Z")
    due = output_action(
        "adjustdate", "苹果提醒时间", WFDate=token_text(source=epoch), WFAdjustOperation="Add",
        WFDuration={
            "WFSerializationType": "WFQuantityFieldValue",
            "Value": {"Unit": "sec", "Magnitude": output_ref(seconds)},
        },
        WFAdjustOffsetPicker={
            "WFSerializationType": "WFTimeOffsetValue",
            "Value": {"Unit": "Second", "Operation": "Add", "Value": output_ref(seconds)},
        },
    )
    due_text = output_action("format.date", "带时区的提醒时间", WFDate=token_text(source=due),
                             WFDateFormatStyle="ISO 8601", WFISO8601IncludeTime=True)
    confirmed_seconds = output_action(
        "gettimebetweendates", "核对 Unix 秒数", WFTimeUntilFromDate=token_text(source=epoch),
        WFInput=token_text(source=due_text), WFTimeUntilUnit="Seconds",
    )
    difference = output_action("math", "时间差（应为零）", WFInput=attachment(confirmed_seconds),
                               WFMathOperation="-", WFMathOperand=attachment(seconds))
    create = action("addnewreminder", WFCalendarItemTitle=token_text(source=title),
                    WFAlertEnabled="Alert", WFAlertCondition="At Time",
                    WFAlertCustomTime=token_text(source=due_text),
                    WFCalendarItemNotes=token_text(RECORD_NOTE, record_id))
    update = request("写回导入状态", credential, join_text(endpoint, "/", record_id), "PUT",
                     record_fields(item(IMPORT_FIELD, token_text("已导入"))))
    update_code = value(update, "code", "写回返回码")
    import_verified = [
        linked, linked_count,
        *condition(linked_count, [create], matches="0"),
        update, update_code,
        *condition(update_code, [], [action(
            "notification", WFNotificationActionBody=token_text("飞书导入状态写回失败，返回码 ", update_code),
        )], matches="0"),
    ]
    ready = [
        title, millis, seconds, epoch, due, due_text, confirmed_seconds, difference,
        *condition(difference, import_verified, [
            action("notification", WFNotificationActionTitle=token_text("仍待导入：", title),
                   WFNotificationActionBody=token_text("截止时间转换失败，实际解析为：", due_text)),
        ], matches="0"),
    ]
    import_pending = [
        records,
        action("repeat.each", GroupingIdentifier=group, WFControlFlowMode=0, WFInput=attachment(records)),
        record_id, fields, keys,
        *condition(keys, condition(keys, ready, contains="截止时间"), contains="任务标题"),
        action("repeat.each", GroupingIdentifier=group, WFControlFlowMode=2),
    ]
    return [
        response, code,
        *condition(code, [data, total, *condition(total, [], import_pending, matches="0")], [
            action("notification", WFNotificationActionBody=token_text("飞书新任务查询失败，返回码 ", code)),
        ], matches="0"),
    ]


MAIN_NAME = "新增必做"
SYNC_NAME = "同步必做状态"
URL_PROMPT = "粘贴任务收件箱的完整网址（含 /base/ 和 table=tbl）"
BASE_PATTERN = r"(?<=/base/)[A-Za-z0-9_-]+(?=/?\?)"
TABLE_PATTERN = r"(?<=[?&]table=)tbl[A-Za-z0-9]+(?=&|#|$)"
LINK_PATTERN = (r"^https://[A-Za-z0-9.-]+\.feishu\.cn/base/(?!pt-)[A-Za-z0-9_-]+/?\?"
                r"(?:(?!table=)[^&#?\s]*&)*table=tbl[A-Za-z0-9]+"
                r"(?:&(?!table=)[^&#?\s]*)*(?:#[^?&\s]*)?$")


def join_text(*parts):
    text = ""
    refs = {}
    for part in parts:
        if isinstance(part, str):
            text += part
        else:
            position = len(text.encode("utf-16-le")) // 2
            refs[f"{{{position}, 1}}"] = output_ref(part)
            text += "\uFFFC"
    if not refs:
        return text
    return {"WFSerializationType": "WFTextTokenString",
            "Value": {"string": text, "attachmentsByRange": refs}}


def stop(message):
    return [action("showresult", Text=message), action("exit")]


def credential_action():
    return output_action("gettext", "飞书授权码", WFTextActionText=TOKEN_PLACEHOLDER)


def check_credential(credential):
    invalid = stop("请在指令顶部填入这张表的多维表格授权码，不加 Bearer 前缀。")
    return [*condition(credential, invalid), *condition(credential, invalid, matches=TOKEN_PLACEHOLDER),
            *condition(credential, invalid, contains=" ")]


def universal():
    link = output_action("gettext", "任务收件箱链接", WFTextActionText=URL_PROMPT)
    credential = credential_action()
    def match(name, pattern):
        return output_action("text.match", name, text=token_text(source=link), WFMatchTextPattern=pattern)
    valid = match("数据表链接", LINK_PATTERN)
    base = match("多维表格标识", BASE_PATTERN)
    table = match("数据表编号", TABLE_PATTERN)
    endpoint = output_action("gettext", "飞书记录地址", WFTextActionText=join_text(
        "https://base-api.feishu.cn/open-apis/bitable/v1/apps/", base, "/tables/", table, "/records"))
    setup = [
        action("comment", WFCommentActionText="只需设置下方两项。直接运行新增任务，运行「同步必做状态」同步。请勿分享已填授权码的指令。"),
        link, credential,
        *condition(link, stop("这是知识库链接。请用项目中的转换工具取得 /base/ 链接，或在云空间创建独立副本后使用其链接和授权码。"), contains="/wiki/"),
        valid, *condition(valid, stop(URL_PROMPT + "。请从浏览器地址栏复制，勿选工作流或仪表盘。")),
        *check_credential(credential), base, table, endpoint,
    ]
    return shared_workflow(credential, endpoint, setup, [(link, URL_PROMPT)])


def shared_workflow(credential, endpoint, setup, questions):
    probe = request("检查副本", credential, join_text(endpoint, "?page_size=1"), "GET")
    code = value(probe, "code", "连接返回码")
    message = value(probe, "msg", "连接错误说明")
    mode = output_action("gettext", "运行模式", WFTextActionText={
        "WFSerializationType": "WFTextTokenString",
        "Value": {"string": "\uFFFC", "attachmentsByRange": {"{0, 1}": {"Type": "ExtensionInput"}}}})
    actions = [
        *setup, mode,
        *condition(mode, [*sync_actions(credential, endpoint), action("exit")], matches=SYNC_NAME),
        probe, code,
        *condition(code, [], [message, *stop(join_text("连接失败 ", code, " ", message,
            "。请核对链接和授权码是否来自同一份副本。未创建提醒。"))], matches="0"),
        *create_actions(credential, endpoint),
    ]
    result = workflow(MAIN_NAME, actions, [*questions, (credential, "粘贴同一份副本的多维表格授权码")])
    result["WFWorkflowHasShortcutInputVariables"] = True
    result["WFWorkflowInputContentItemClasses"] = ["WFStringContentItem"]
    return result


def sync_launcher():
    mode = output_action("gettext", "运行模式", WFTextActionText=SYNC_NAME)
    return workflow(SYNC_NAME, [mode, action("runworkflow", WFWorkflowName=MAIN_NAME,
                                             WFInput=attachment(mode))])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--variant", choices=("create", "sync"), required=True)
    parser.add_argument("--url", help="飞书数据表完整网址")
    parser.add_argument("--base-token", help="飞书多维表格 /base/ 后的标识")
    parser.add_argument("--table-id", help="链接中 table= 后的 tbl… 标识")
    parser.add_argument("--preset", action="store_true", help="预设副本地址，保留通用版同步入口")
    args = parser.parse_args()
    if args.url is not None:
        if args.base_token or args.table_id:
            parser.error("网址和手填标识只能选一种")
        try:
            url = urlsplit(args.url.strip())
        except ValueError:
            parser.error("网址无效，请从浏览器地址栏重新复制")
        base = re.fullmatch(r"/base/([A-Za-z0-9_-]+)/?", url.path)
        if url.scheme != "https" or not (url.hostname or "").endswith(".feishu.cn") or not base:
            parser.error("请打开独立多维表格，复制含 /base/ 的飞书网址。知识库链接和授权码不能用于生成。")
        tables = parse_qs(url.query).get("table", [])
        if len(tables) != 1 or not tables[0].startswith("tbl"):
            parser.error("请点击左侧数据表「任务收件箱」，复制含 table=tbl 的网址，勿选工作流或仪表盘")
        args.base_token, args.table_id = base[1], tables[0]
    if not args.preset and args.base_token is None and args.table_id is None:
        shortcut = universal() if args.variant == "create" else sync_launcher()
        args.output.write_bytes(plistlib.dumps(shortcut, fmt=plistlib.FMT_BINARY, sort_keys=False))
        return
    if not args.base_token or not args.table_id:
        parser.error("请提供数据表网址，或同时提供 Base 标识与数据表 ID")
    if not re.fullmatch(r"[A-Za-z0-9_-]+", args.base_token) or args.base_token.startswith("pt-"):
        parser.error("--base-token 应填写多维表格标识")
    if not re.fullmatch(r"tbl[A-Za-z0-9]+", args.table_id):
        parser.error("--table-id 应填写 tbl 开头的数据表 ID")
    endpoint = (
        "https://base-api.feishu.cn/open-apis/bitable/v1/apps/"
        f"{args.base_token}/tables/{args.table_id}/records"
    )
    credential = credential_action()
    create = args.variant == "create"
    if args.preset:
        setup = [credential, *check_credential(credential)]
        shortcut = shared_workflow(credential, endpoint, setup, []) if create else sync_launcher()
    else:
        body = create_actions if create else sync_actions
        shortcut = workflow("新增必做（可同步）" if create else "同步必做状态",
                            [credential, *check_credential(credential), *body(credential, endpoint)],
                            [(credential, "输入你自己的飞书多维表格授权码")])
    args.output.write_bytes(plistlib.dumps(shortcut, fmt=plistlib.FMT_BINARY, sort_keys=False))


if __name__ == "__main__":
    main()
