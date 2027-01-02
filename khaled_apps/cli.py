# -*- coding: utf-8 -*-
"""cli.py — وضع سطر الأوامر: khaled-apps list | info | remove."""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import traceback

from . import __version__, apps, arabic, data, exec_util, safety


def _print_header(text):
    print()
    print(text)
    print("=" * min(len(text) + 6, 72))


def _out(text=""):
    """طباعة ما تفشلش أبدًا: UTF-8، وتفريغ فوري، وبديل لو الترميز اتخنق."""
    try:
        sys.stdout.write("%s\n" % text)
        sys.stdout.flush()
    except UnicodeEncodeError:
        data_ = str(text).encode("utf-8", "replace").decode("utf-8", "replace")
        sys.stdout.write("%s\n" % data_)
        sys.stdout.flush()


def _write_startup_timing():
    """بيكتب ملف زمن الفتح بعد أي أمر بيعمل مسح (آخر فتحة بس)."""
    try:
        if apps.debug_timing():
            apps.write_startup_timing()
    except Exception:
        pass


def _debug_log_path():
    """مسار ملف سجل التشخيص (بيتكتب مع كل --debug)."""
    base = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
    return os.path.join(base, "khaled-apps", "debug.log")


def debug_report(section="all"):
    """تقرير التشخيص على stderr خطوة بخطوة، ومحفوظ في ملف كمان.

    كل سطر بيتكتب ويتفلش فورًا على stderr (ومعاه ملف سجل)، من غير pager
    ومن غير أي تأخير، عشان يبان حتى لو البرنامج عمال يقرا في حاجة بطيئة.
    """
    log_path = _debug_log_path()
    log = None
    try:
        os.makedirs(os.path.dirname(log_path), exist_ok=True)
        log = open(log_path, "w", encoding="utf-8", errors="replace")
    except Exception:
        log = None

    def out(line=""):
        text = str(line)
        for stream in (sys.stderr, log):
            if stream is None:
                continue
            try:
                stream.write(text + "\n")
                stream.flush()
            except UnicodeEncodeError:
                try:
                    stream.write(text.encode("ascii", "replace")
                                 .decode("ascii") + "\n")
                    stream.flush()
                except Exception:
                    pass
            except Exception:
                pass

    try:
        return _debug_body(out, section, log_path)
    except KeyboardInterrupt:
        out("-- اتوقف بأمر منك (Ctrl+C) --")
        return 1
    except BaseException:
        out("-- تعذّر إكمال التشخيص --")
        out(traceback.format_exc())
        return 1
    finally:
        apps._PROGRESS[0] = None
        try:
            if log is not None:
                log.close()
        except Exception:
            pass


def _debug_progress(out):
    """يطبع كل مرحلة من مراحل القراءة أول ما تبدأ وأول ما تخلص."""
    def progress(phase, info):
        if phase == "start":
            out("  بقرا ملفات .desktop ...")
        elif phase == "desktop":
            out("  ملفات .desktop: %s ملف، %s مقبول، %.2f ث"
                % (info.get("desktop_files", 0),
                   info.get("desktop_accepted", 0), info.get("desktop", 0.0)))
        elif phase == "owners":
            out("  الحزمة المالكة (%s مسار): %.2f ث — %s"
                % (info.get("owners_count", 0), info.get("owners", 0.0),
                   info.get("owners_how", "")))
        elif phase == "dpkg":
            out("  بيانات %s حزمة (نداء واحد): %.2f ث"
                % (info.get("dpkg_meta_count", 0), info.get("dpkg_meta", 0.0)))
        elif phase == "base_set":
            out("  حزم أساس التوزيعة: %.2f ث" % info.get("base_set", 0.0))
        elif phase == "snap_list_begin":
            out("  snap list ...")
        elif phase == "snap_list":
            out("  snap list: %.2f ث" % info.get("snap_list", 0.0))
        elif phase == "snap_info_begin":
            out("  snap info %s ..." % info.get("name"))
        elif phase == "snap_info":
            out("  snap info %s: %.2f ث (كود %s)"
                % (info.get("name"), info.get("seconds", 0.0), info.get("rc")))
        elif phase == "flatpak_list_begin":
            out("  flatpak list ...")
        elif phase == "flatpak_list":
            out("  flatpak list: %.2f ث" % info.get("flatpak_list", 0.0))
    return progress


def _debug_body(out, section, log_path):
    out("=== تشخيص مدير البرامج ===")
    out("الإصدار: %s" % __version__)
    out("بايثون: %s" % sys.version.split()[0])
    out("ترميز المخرجات: %s" % getattr(sys.stdout, "encoding", "?"))
    out("التقرير بيتحفظ كمان في: %s" % log_path)
    out("ملف زمن الفتح: %s" % apps.startup_timing_path())
    out("")
    out("-- قراءة البرامج --")

    pkgs = []
    try:
        pkgs = apps.scan(force=True, progress=_debug_progress(out))
    except Exception:
        out("-- فشل مسح ملفات .desktop --")
        out(traceback.format_exc())
    out("")

    out("-- مجلدات ملفات .desktop --")
    for line in apps.debug_text():
        out(line)
    if not apps.debug_text():
        out("  صفر")
    out("")

    timing = apps.debug_timing()
    if timing:
        out("-- زمن بناء القايمة --")
        out("  الإجمالي: %.2f ثانية" % timing.get("scan", 0.0))
        out("  ملفات .desktop: %.2f ث (%s ملف، %s مقبول)"
            % (timing.get("desktop", 0.0), timing.get("desktop_files", 0),
               timing.get("desktop_accepted", 0)))
        if "owners" in timing:
            out("  الحزمة المالكة (%s مسار): %.2f ث — %s"
                % (timing.get("owners_count", 0), timing["owners"],
                   timing.get("owners_how", "")))
        if "dpkg_meta" in timing:
            out("  بيانات %s حزمة (نداء واحد): %.2f ث"
                % (timing.get("dpkg_meta_count", 0), timing["dpkg_meta"]))
        if "base_set" in timing:
            out("  حزم أساس التوزيعة: %.2f ث" % timing["base_set"])
        out("  snap: قايمة %.2f ث | أحجام من الملفات: %s تطبيق | "
            "snap info: %s نداء %.2f ث"
            % (timing.get("snap_list", 0.0), timing.get("snap_from_file", 0),
               timing.get("snap_info_calls", 0), timing.get("snap_info", 0.0)))
        out("  flatpak: قايمة %.2f ث" % timing.get("flatpak_list", 0.0))
        slow = timing.get("slowest") or []
        if slow:
            out("  أبطأ تطبيق: %.3f ث (%s)" % (slow[0][0], slow[0][1]))
            for seconds, name, source in slow[1:3]:
                out("              %.3f ث (%s)" % (seconds, name))
        out("")

    protected = [p for p in pkgs if getattr(p, "protected", False)]
    no_pkg = [p for p in pkgs if not getattr(p, "package", None)]
    by_source = {}
    for p in pkgs:
        by_source[p.kind] = by_source.get(p.kind, 0) + 1

    try:
        sys_time = apps.system_install_time()
        out("وقت تنزيل النظام المستخدم: %s"
            % (time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(sys_time))
               if sys_time else "غير معروف"))
    except Exception as exc:
        out("وقت تنزيل النظام: تعذّر (%s)" % exc)
    own = [p for p in pkgs if getattr(p, "own", False)]
    shipped = [p for p in pkgs if not getattr(p, "own", False)]
    out("من عندك: %d | جاي مع النظام: %d" % (len(own), len(shipped)))
    out("  أول 10 من عندك: %s"
        % ("، ".join(a.name for a in own[:10]) or "صفر"))
    out("  أول 10 جاي مع النظام: %s"
        % ("، ".join(a.name for a in shipped[:10]) or "صفر"))
    hidden = [p for p in pkgs if getattr(p, "hidden", False)]
    out("مخفي (NoDisplay/Hidden): %d" % len(hidden))
    if hidden:
        out("  %s" % "، ".join(a.name for a in hidden[:10]))
    out("")

    out("-- النتيجة --")
    out("تطبيقات ظاهرة: %s | محمية: %d | بدون حزمة (حذفها مقفول): %d"
        % (len(pkgs) or "صفر", len(protected), len(no_pkg)))
    for src in sorted(by_source):
        out("  من %s: %d" % (src, by_source[src]))
    if not by_source:
        out("  صفر — مفيش أي ملف .desktop مقبول")
    out("")

    out("-- أول 20 تطبيق --")
    for p in pkgs[:20]:
        out("  %-34s %-8s %-22s %s"
            % ((p.name or "")[:34], p.kind or "-",
               (p.package or "بدون حزمة")[:22],
               "محمي" if getattr(p, "protected", False) else ""))
    if not pkgs:
        out("  صفر")
    return 0


def cmd_why(args):
    """ليه التطبيق ده ظاهر كده: من أي ملف، وأي حزمة، وليه الحذف متاح أو لأ."""
    needle = args.name.strip().lower()
    found = apps.scan()
    match = None
    for a in found:
        if needle in ((a.name or "").lower(), (a.id or "").lower(),
                      (a.package or "").lower()):
            match = a
            break
    if match is None:
        for a in found:
            if needle in (a.name or "").lower():
                match = a
                break
    print("=== ليه «%s»؟ ===" % args.name)
    if match is None:
        print("مفيش تطبيق بالاسم ده في ملفات .desktop.")
        print("جرّب: khaled-apps list")
        return 1
    print("الاسم: %s" % match.name)
    print("الملف: %s" % match.entry_path)
    print("المصدر: %s" % match.kind)
    print("الحزمة المالكة: %s"
          % (match.package or "مفيش (سكربت أو .deb محلي)"))
    if match.version:
        print("الإصدار: %s" % match.version)
    if match.size_bytes is None:
        print("الحجم: بحسبه دلوقتي…")
        try:
            apps.compute_size(match)
        except Exception:
            pass
    print("الحجم: %s" % arabic.format_size(match.size_bytes))
    print("")
    print("-- من فين جه الحجم والإصدار --")
    debug = getattr(match, "size_debug", None) or []
    if not debug:
        print("  (مفيش خطوات مسجّلة — الحزمة مش معروفة، فالحجم جه من مصادر تانية)")
    for step, cmd, out, err, rc in debug:
        print("  الخطوة: %s" % step)
        if cmd:
            print("    الأمر: %s" % cmd)
        if out:
            print("    المخرجات: %s" % out.replace("\n", " | "))
        if err:
            print("    الخطأ: %s" % err)
        print("    كود الخروج: %s" % rc)
    if match.size_bytes:
        print("  الحجم النهائي: %s" % arabic.format_size(match.size_bytes))
    else:
        print("  الحجم النهائي: غير معروف")

    print("محمي: %s" % (("نعم — " + (match.protected_reason or ""))
                        if match.protected else "لا"))
    print("نزّلته بعد النظام: %s" % ("نعم" if match.own else "لا — جاي مع النظام"))
    if match.installed_at:
        print("وقت التنزيل: %s" % time.strftime(
            "%Y-%m-%d %H:%M:%S", time.localtime(match.installed_at)))
    if getattr(match, "hidden", False):
        print("مخفي: نعم — %s" % (match.hidden_reason or ""))
    print("الحذف: %s" % (("متاح" if match.can_remove
                          else "مقفول — " + (match.remove_reason or ""))))
    print("الأمر: %s" % match.exec)
    return 0


def _print_debug(pkgs, section="all"):
    """تقرير التشخيص: كل مصدر وعدده وعينته، كل خطوة استبعاد، والنتيجة."""
    _out("=== تشخيص قراءة البرامج ===")
    _out("الإصدار: %s" % __version__)
    _out("بايثون: %s" % sys.version.split()[0])
    _out("")

    try:
        steps = data.diag()
    except Exception as exc:                      # ما نطلعش فاضيين أبدًا
        steps = []
        _out("تعذّر قراءة خطوات التشخيص: %s" % exc)

    if not steps:
        _out("مفيش خطوات مسجّلة. جرّب: khaled-apps list --debug --refresh")
    for label, n, note in steps:
        _out("%-46s %5s%s" % (label, n if n else "صفر",
                              ("   ← " + note) if note else ""))

    users = [p for p in pkgs if getattr(p, "group", "system") == "user"]
    system = [p for p in pkgs if getattr(p, "group", "system") == "system"]
    protected = [p for p in pkgs if getattr(p, "protected", False)]
    _out("")
    _out("النتيجة النهائية: %s برنامج (مستخدم: %s، نظام: %s، محمي: %s)"
         % (len(pkgs) or "صفر", len(users), len(system), len(protected)))

    errs = data.last_errors()
    if errs:
        _out("")
        _out("تحذيرات:")
        for e in errs:
            _out("  - %s" % e)

    if section and section != "all":
        picked = users if section == "user" else system
        title = ("البرامج المثبتة من المستخدم" if section == "user"
                 else "برامج النظام")
        _out("")
        _out("قسم «%s»: %s برنامج" % (title, len(picked) or "صفر"))
        for p in picked[:40]:
            _out("  %-32s %-10s %-14s %s"
                 % (p.name, p.kind, getattr(p, "category", "") or "-",
                    getattr(p, "origin", "") or "-"))
        if len(picked) > 40:
            _out("  … و%s غيرهم" % (len(picked) - 40))

    if not pkgs:
        _out("")
        _out("مفيش أي برنامج ظاهر خالص. ابعتلي المخرجات دي كلها.")
    return 0


def cmd_list(args):
    pkgs = apps.scan(force=args.refresh)

    if getattr(args, "debug", False):
        return _print_debug(pkgs, getattr(args, "section", "all"))

    if args.type and args.type != "all":
        pkgs = [p for p in pkgs if p.kind == args.type]
    if args.search:
        q = args.search.lower()
        pkgs = [p for p in pkgs
                if q in p.name.lower() or q in (p.description or "").lower()]

    if args.json:
        print(json.dumps([p.to_dict() for p in pkgs], ensure_ascii=False, indent=2))
        return 0

    if not pkgs:
        print("لا توجد برامج مطابقة.")
        return 0

    print("عدد التطبيقات: %d" % len(pkgs))
    print("-" * 78)
    for p in pkgs:
        size = arabic.format_size(p.size_bytes)
        print("%-32s %-8s %-9s %-22s" % ((p.name or "")[:32], p.kind or "-",
                                         size, (p.package or "بدون حزمة")[:22]))
        if p.description:
            print("    %s" % p.description[:110])
        if getattr(p, "protected", False):
            print("    محمي: %s" % (p.protected_reason or ""))
    print("-" * 78)
    print("للتفاصيل: khaled-apps info <الاسم>   |   للإزالة: khaled-apps remove <الاسم>")
    return 0


def cmd_info(args):
    pkg = data.get_package(args.name, args.type if args.type != "all" else None)
    if not pkg:
        print("لم أجد برنامجًا اسمه «%s»." % args.name)
        return 1

    if args.json:
        print(json.dumps(pkg.to_dict(), ensure_ascii=False, indent=2))
        return 0

    _print_header("تفاصيل: %s" % pkg.name)
    print("النوع        : %s" % pkg.kind)
    print("الإصدار      : %s" % (pkg.version or "غير معروف"))
    print("الحجم        : %s" % arabic.format_size(pkg.size_bytes))
    if pkg.section:
        print("القسم        : %s" % pkg.section)
    if pkg.priority:
        print("الأولوية     : %s" % pkg.priority)
    print()
    print("الوصف (%s):" % ("عربي" if pkg.desc_ar else "إنجليزي"))
    print("  %s" % (pkg.description or "لا يوجد وصف"))
    if pkg.desc_ar and pkg.synopsis and pkg.desc_source:
        print()
        print("الوصف الأصلي بالإنجليزية:")
        print("  %s" % pkg.synopsis)

    if pkg.kind == "apt":
        why = safety.protected_reason(pkg.name, data.dpkg_meta([pkg.name]).get(pkg.name, {}),
                                      data.base_set())
        if why:
            print()
            print("⚠ محمي من الإزالة: %s" % why)
    return 0


def _confirm(prompt):
    try:
        answer = input(prompt).strip().lower()
    except (EOFError, KeyboardInterrupt):
        print()
        return False
    return answer in ("نعم", "yes", "y", "ن", "1")


def _explain_missing(name):
    """لماذا لا يوجد هذا الاسم في القائمة؟ (محمي؟ تبعية؟ غير مثبّت؟)"""
    meta = data.dpkg_meta([name]).get(name)
    if meta and meta.get("installed"):
        why = safety.protected_reason(name, meta, data.base_set())
        if why:
            print("لا يمكن إزالة «%s»: %s." % (name, why))
            print("لم يُحذف أي شيء.")
            return 2
        print("«%s» مثبّت على الجهاز لكنه ليس ضمن برامجك المثبّتة يدويًا "
              "(غالبًا سُحب تلقائيًا كتبعية)." % name)
        print("لم يُحذف أي شيء. لإزالته بنفسك: sudo apt remove --purge %s" % name)
        return 1
    print("لم أجد برنامجًا اسمه «%s» على هذا الجهاز — لم أزِل شيئًا." % name)
    return 1


def cmd_remove(args):
    pkg = data.get_package(args.name, args.type if args.type != "all" else None)
    if not pkg:
        return _explain_missing(args.name)

    meta_fn = data.dpkg_meta
    base = data.base_set()
    if pkg.kind == "apt":
        plan = safety.build_apt_plan(pkg.name, meta_fn, base, size_fn=data.size_of)
    elif pkg.kind == "snap":
        plan = safety.build_snap_plan(pkg.name, meta_fn, base)
    else:
        plan = safety.build_flatpak_plan(pkg.name, meta_fn, base)

    if not plan.allowed:
        _print_header("مرفوض — لم يُحذف أي شيء")
        print(plan.reason_ar)
        return 2

    _print_header("فحص الإزالة: %s" % pkg.name)
    print("البرنامج      : %s (%s)" % (pkg.name, pkg.kind))
    print("الإصدار       : %s" % (pkg.version or "غير معروف"))
    print("الحزم التي ستُزال (%d):" % len(plan.packages))
    for n in plan.packages:
        mark = "  ← المطلوب" if n == pkg.name else ""
        print("   - %s%s" % (n, mark))
    print()
    print("المساحة التي ستُتحرر: %s" % arabic.format_size(plan.freed_bytes))
    for w in plan.warnings:
        print("⚠ %s" % w)
    for n in plan.notes:
        print("ℹ %s" % n)

    print()
    print("الأمر الذي سيُنفَّذ:")
    print("  " + " ".join(safety.removal_command(plan)))

    if not args.yes:
        if not sys.stdin.isatty():
            print()
            print("لم يتم التأكيد (لا توجد طرفية تفاعلية). استخدم --yes للتأكيد المسبق.")
            return 3
        print()
        print("اكتب «نعم» للتأكيد، أو أي شيء آخر للإلغاء.")
        if not _confirm("تأكيد الإزالة: "):
            print("أُلغي — لم يُحذف أي شيء.")
            return 3

    # إعادة الفحص قبل التنفيذ
    if pkg.kind == "apt":
        ok, fresh, msg = safety.recheck_apt_plan(plan, meta_fn, base)
        if not ok:
            print()
            print(msg)
            return 2
        plan = fresh

    result = exec_util.execute_plan(plan)
    if result["status"] == "terminal":
        print()
        print(result["message_ar"])
        argv = result.get("fallback_argv")
        if argv:
            print()
            print("نفّذ الأمر التالي بنفسك:")
            print("  sudo " + " ".join(argv))
        return 4
    print()
    if result.get("output"):
        print(result["output"])
    print(result["message_ar"])
    data.refresh()
    return 0 if result["status"] == "ok" else 1


def cmd_doctor(args):
    src = data.sources_available()
    _print_header("فحص الجهاز — الإصدار %s" % __version__)
    print("apt/dpkg      : %s" % ("متاح" if src["apt"] else "غير متاح"))
    print("snap          : %s" % ("متاح" if src["snap"] else "غير مثبّت"))
    print("flatpak       : %s" % ("متاح" if src["flatpak"] else "غير مثبّت"))
    mode = exec_util.privilege_mode()
    print("الصلاحيات     : %s" % {"root": "تعمل كمدير", "pkexec": "pkexec متاح",
                                  "none": "pkexec غير متاح (سنستخدم sudo في طرفية)"}[mode])
    print("حزم أساس      : %d حزمة محمية" % len(data.base_set()))
    print("ترجمة عربية   : %d وصف من النظام، %d من القاموس المدمج"
          % (len(arabic.apt_arabic_descriptions()), len(arabic.GLOSSARY)))
    try:
        pkgs = data.list_packages(force=True)
        counts = {}
        for p in pkgs:
            counts[p.kind] = counts.get(p.kind, 0) + 1
        print("البرامج       : %d إجمالًا (%s)"
              % (len(pkgs), "، ".join("%s: %d" % (k, v) for k, v in sorted(counts.items()))))
    except Exception as exc:
        print("البرامج       : تعذّرت القراءة: %s" % exc)
    for e in data.last_errors():
        print("⚠ %s" % e)
    return 0


def build_parser():
    p = argparse.ArgumentParser(
        prog="khaled-apps",
        description="مدير البرامج — اعرض برامجك المثبّتة وأزلها بأمان.",
        epilog="أمثلة: khaled-apps list | khaled-apps info vlc | khaled-apps remove vlc")
    p.add_argument("--version", action="version", version="khaled-apps %s" % __version__)
    sub = p.add_subparsers(dest="command")

    pl = sub.add_parser("list", help="اعرض البرامج المثبّتة يدويًا")
    pl.add_argument("--type", default="all", choices=["all", "apt", "snap", "flatpak"])
    pl.add_argument("--search", default="", help="بحث بالاسم أو الوصف")
    pl.add_argument("--refresh", action="store_true", help="أعد قراءة القائمة")
    pl.add_argument("--json", action="store_true")
    pl.add_argument("--debug", action="store_true",
                    help="اعرض خطوات الفلترة وعدد الحزم عند كل خطوة")
    pl.add_argument("--section", default="user",
                    choices=["all", "user", "system"],
                    help="اعرض قسمًا واحدًا بس")
    pl.add_argument("--all", action="store_true",
                    help="اعرض كل المثبت، مش برامج المستخدم بس")
    pl.set_defaults(func=cmd_list)

    pi = sub.add_parser("info", help="تفاصيل برنامج")
    pi.add_argument("name")
    pi.add_argument("--type", default="all", choices=["all", "apt", "snap", "flatpak"])
    pi.add_argument("--json", action="store_true")
    pi.set_defaults(func=cmd_info)

    pr = sub.add_parser("remove", help="أزل برنامجًا (مع فحص وتأكيد)")
    pr.add_argument("name")
    pr.add_argument("--type", default="all", choices=["all", "apt", "snap", "flatpak"])
    pr.add_argument("--yes", action="store_true", help="تأكيد مسبق بدون سؤال")
    pr.set_defaults(func=cmd_remove)

    pd = sub.add_parser("doctor", help="فحص الجهاز والمصادر")
    pd.set_defaults(func=cmd_doctor)

    pg = sub.add_parser("gui", help="افتح الواجهة الرسومية")
    pg.set_defaults(func=lambda a: _run_gui())

    pw = sub.add_parser("why", help="ليه الحزمة دي اتصنفت كده؟")
    pw.add_argument("name", help="اسم الحزمة")
    pw.set_defaults(func=cmd_why)

    ps = sub.add_parser("shortcut", help="الاختصار العام Ctrl+Alt+A")
    ps.add_argument("action", nargs="?", default="status",
                    choices=["status", "install", "uninstall"])
    ps.set_defaults(func=cmd_shortcut)

    return p


def cmd_shortcut(args):
    from . import shortcut as sc
    ok, why = sc.available()
    if not ok:
        print(why)
        return 1
    if args.action == "install":
        status, msg = sc.install(None)
        print(msg)
        return 0 if status == "ok" else 1
    if args.action == "uninstall":
        status, msg = sc.uninstall()
        print(msg)
        return 0 if status in ("ok", "absent") else 1
    status, msg = sc.status()
    print(msg)
    return 0 if status == "ok" else 1


def _run_gui():
    try:
        from . import gui
        return gui.main([])
    except Exception as exc:
        print("تعذّر فتح الواجهة الرسومية: %s" % exc)
        print("جرّب من داخل جلسة سطح المكتب، أو استخدم: khaled-apps list")
        return 1


def main(argv=None):
    try:                       # عشان العربي ما يتخنقش لو الترميز مش UTF-8
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    argv = list(sys.argv[1:] if argv is None else argv)

    # --debug بيتنفّذ هنا قبل argparse وقبل أي عمل تقيل: مستحيل يطلع فاضي
    if "--debug" in argv:
        section = "all"
        if "--section" in argv:
            i = argv.index("--section")
            if i + 1 < len(argv):
                section = argv[i + 1]
        code = debug_report(section)
        _write_startup_timing()
        return code

    parser = build_parser()
    if not argv:
        # بدون أمر: افتح الواجهة لو أمكن، وإلا اطبع المساعدة
        if _run_gui() == 0:
            return 0
        parser.print_help()
        return 0
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return 0
    try:
        return args.func(args)
    except BrokenPipeError:
        return 0
    except KeyboardInterrupt:
        print("\nأُلغي.")
        return 130
    finally:
        _write_startup_timing()


if __name__ == "__main__":
    sys.exit(main())
