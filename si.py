"""Sinhala translation. _(text) returns the Sinhala text when Sinhala is on, else the English unchanged.

Keys are the exact English shown in the app. "{}" in a key matches any text; the matched parts are translated too
(so "Last opened 4 days ago" uses "Last opened {}" and "{} days ago"). Sinhala values may reorder parts with {0}, {1}.
Text with no match is split on " · " and ", " and each part is tried. Anything still unknown stays in English.
"""
import os, re

LANGUAGES = [("auto", "Automatic"), ("en", "English"), ("si", "සිංහල")]
LANG = "en"


def set_language(pref):
    global LANG
    env = os.environ.get("LANGUAGE") or os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG", "")
    LANG = pref if pref in ("en", "si") else "si" if env.startswith("si") else "en"


_patterns = None


def _(s):
    if LANG != "si" or not s:
        return s
    if s in SI:
        return SI[s]
    global _patterns
    if _patterns is None:
        _patterns = [(re.compile("^" + re.escape(k).replace(r"\{\}", "(.+?)") + "$", re.S), v, " · " in k)
                     for k, v in sorted(SI.items(), key=lambda kv: -len(kv[0])) if "{}" in k]
    # Templates that contain " · " first, then split on " · ", so a short template like "Freed {}" can't swallow
    # a whole "a · b · c" line. Then the other templates, then split on ", ".
    for group, sep in ((True, " · "), (False, ", ")):
        for rx, v, dotted in _patterns:
            if dotted == group and (m := rx.match(s)):
                return v.format(*(_(g) for g in m.groups()))
        if sep in s:
            return sep.join(_(p) for p in s.split(sep))
    return s


SI = {
    # safety labels
    "Safe": "ආරක්ෂිතයි", "Caution": "ප්‍රවේශමෙන්", "Review": "පරීක්ෂා කරන්න",
    "Rebuilt automatically. Ticked for you": "ස්වයංක්‍රීයව නැවත හැදේ. ඔබ වෙනුවෙන් තෝරා ඇත",
    "Usually fine, may need re-downloading": "සාමාන්‍යයෙන් ගැටලුවක් නැත, නැවත බාගැනීමට සිදු විය හැක",
    "Could be personal. Check each item": "පුද්ගලික ගොනු විය හැක. එකින් එක පරීක්ෂා කරන්න",

    # sidebar, header, menu
    "Overview": "සාරාංශය", "Clean": "පිරිසිදු කරන්න", "Cleanup": "පිරිසිදු කිරීම", "Explore": "ගවේෂණය", "Manage": "කළමනාකරණය",
    "History": "ඉතිහාසය", "Disk Usage": "තැටි භාවිතය", "System Info": "පද්ධති තොරතුරු",
    "Startup Apps": "ආරම්භක යෙදුම්", "Restore": "ප්‍රතිසාධනය", "Activity Log": "ක්‍රියාකාරකම් සටහන",
    "Scan Again": "නැවත පරීක්ෂාව", "Scan again": "නැවත පරීක්ෂා කරන්න", "Preferences": "සැකසුම්",
    "Open Activity Log File": "ක්‍රියාකාරකම් සටහන් ගොනුව විවෘත කරන්න", "About Clean Factory": "Clean Factory ගැන",
    "Main menu": "ප්‍රධාන මෙනුව", "Nothing selected": "කිසිවක් තෝරා නැත", "Review & Clean…": "පරීක්ෂා කර පිරිසිදු කරන්න…",
    "{} items selected · {}": "අයිතම {0}ක් තෝරා ඇත · {1}", "{} item selected · {}": "අයිතම {0}ක් තෝරා ඇත · {1}",

    # categories (engine)
    "System Junk": "පද්ධති කසළ",
    "App caches, thumbnails, crash reports, old temp files, old snap versions, logs and Trash":
        "යෙදුම් හැඹිලි, සිඟිති රූ, බිඳවැටීම් වාර්තා, පැරණි තාවකාලික ගොනු, පැරණි snap අනුවාද, ලොග් සහ කුණු බඳුන",
    "Package Caches": "පැකේජ හැඹිලි",
    "npm, pip, Yarn, uv, Gradle, Maven, Cargo and Flutter downloads": "npm, pip, Yarn, uv, Gradle, Maven, Cargo සහ Flutter බාගැනීම්",
    "Old Projects": "පැරණි ව්‍යාපෘති",
    "Dependencies and build output your projects can recreate": "ඔබේ ව්‍යාපෘතිවලට නැවත සෑදිය හැකි dependencies සහ build ප්‍රතිදාන",
    "Docker": "Docker",
    "Unused images, stopped containers, volumes and build cache": "භාවිත නොවන images, නැවැත්වූ containers, volumes සහ build හැඹිලිය",
    "Large Files": "විශාල ගොනු", "Big files in your home folder": "ඔබේ home ෆෝල්ඩරයේ ඇති විශාල ගොනු",
    "Duplicates": "අනුපිටපත්",
    "Files with identical contents. One copy is always kept": "එකම අන්තර්ගතය ඇති ගොනු. එක් පිටපතක් සැමවිටම තබා ගනී",
    "Old Downloads": "පැරණි බාගැනීම්",
    "Downloads you haven't opened in a long time": "බොහෝ කලක් විවෘත නොකළ බාගැනීම්",
    "Installed Apps": "ස්ථාපිත යෙදුම්",
    "Apps you may no longer use. Reinstall any time from App Center":
        "ඔබ දැන් භාවිත නොකරන යෙදුම් විය හැක. ඕනෑම වේලාවක App Center වෙතින් නැවත ස්ථාපනය කළ හැක",

    # category page
    "Run a scan to see what can be cleaned here.": "මෙහි පිරිසිදු කළ හැක්කේ මොනවාදැයි බැලීමට පරීක්ෂා කරන්න.",
    "Start Scan": "පරීක්ෂාව අරඹන්න", "All clean": "සියල්ල පිරිසිදුයි",
    "Nothing to clean in this category.": "මෙම කාණ්ඩයේ පිරිසිදු කිරීමට කිසිවක් නැත.",
    "Choose which folder to search for projects": "ව්‍යාපෘති සොයන ෆෝල්ඩරය තෝරන්න",
    "Search": "සොයන්න", "Select Safe": "ආරක්ෂිත", "Select All": "සියල්ල", "Select None": "කිසිවක් නැත",
    "Applies to the items matching your search": "ඔබේ සෙවීමට ගැළපෙන අයිතමවලට පමණි",
    "No matches": "ගැළපීම් නැත", "Try a different search.": "වෙනත් වචනයකින් සොයන්න.",
    "Folder: {}": "ෆෝල්ඩරය: {}", "{} unavailable": "{} ලබා ගත නොහැක",
    "{} of {} items · {}": "අයිතම {1}න් {0}ක් · {2}", "{} items · {}": "අයිතම {0}ක් · {1}", "{} item · {}": "අයිතම {0}ක් · {1}",
    "{} items": "අයිතම {}ක්", "{} item": "අයිතම {}ක්",
    "Show {} more of {} smaller items": "කුඩා අයිතම {1}න් තවත් {0}ක් පෙන්වන්න",
    "Show in Files": "Files හි පෙන්වන්න",
    "Always skip this (add to excluded folders)": "මෙය සැමවිටම මඟහරින්න (බැහැර කළ ෆෝල්ඩරවලට එක් කරන්න)",
    "Finding installed apps…": "ස්ථාපිත යෙදුම් සොයමින්…",

    # disk usage
    "See which folders take the most space. Open a folder to look inside. Nothing is changed here.":
        "වැඩිම ඉඩ ගන්නා ෆෝල්ඩර බලන්න. ඇතුළත බැලීමට ෆෝල්ඩරයක් විවෘත කරන්න. මෙහිදී කිසිවක් වෙනස් නොවේ.",
    "Up one folder": "එක් ෆෝල්ඩරයක් ඉහළට", "Measure again": "නැවත මනින්න",
    "Big folders can take a minute.": "විශාල ෆෝල්ඩරවලට විනාඩියක් පමණ ගත විය හැක.",
    "Measuring {}…": "{} මනිමින්…", "{}% of this folder": "මෙම ෆෝල්ඩරයෙන් {}%", "Less than 1%": "1%ට අඩුයි",
    "This folder is empty, or Clean Factory can't read it.": "මෙම ෆෝල්ඩරය හිස්ය, නැතහොත් Clean Factory හට එය කියවිය නොහැක.",
    "{} in all": "මුළු {}", "{} smaller items not shown": "කුඩා අයිතම {}ක් පෙන්වා නැත",

    # full version notice
    "{} is in the full version": "{} ඇත්තේ සම්පූර්ණ අනුවාදයේ පමණි",
    "The Snap Store version runs in a sandbox and can't reach this. Get the full version (.deb) from {}":
        "Snap Store අනුවාදය sandbox එකක් තුළ ධාවනය වන නිසා මෙයට ළඟා විය නොහැක. සම්පූර්ණ අනුවාදය (.deb) මෙතැනින් ගන්න: {}",

    # startup apps
    "Apps that start by themselves when you log in. Turning one off makes login faster. Nothing is uninstalled, "
    "and you can turn it back on any time.":
        "ඔබ ඇතුළු වන විට ඉබේම ආරම්භ වන යෙදුම්. එකක් අක්‍රිය කිරීමෙන් ඇතුළු වීම වේගවත් වේ. කිසිවක් අස්ථාපනය නොවන අතර "
        "ඕනෑම වේලාවක නැවත සක්‍රිය කළ හැක.",
    "Open Folder": "ෆෝල්ඩරය විවෘත කරන්න",
    "Comes with Ubuntu or a system package. Turn off only if you know you don't need it":
        "Ubuntu හෝ පද්ධති පැකේජයක් සමඟ එයි. ඔබට එය අවශ්‍ය නැති බව විශ්වාස නම් පමණක් අක්‍රිය කරන්න",
    "No startup apps": "ආරම්භක යෙදුම් නැත",
    "Nothing starts by itself when you log in.": "ඔබ ඇතුළු වන විට කිසිවක් ඉබේම ආරම්භ නොවේ.",
    "{} of {} turned on. Caution means it came with Ubuntu or a system package.":
        "{1}න් {0}ක් සක්‍රියයි. ප්‍රවේශමෙන් යනු එය Ubuntu හෝ පද්ධති පැකේජයක් සමඟ ආ බවයි.",
    "{} will start when you log in": "ඔබ ඇතුළු වන විට {} ආරම්භ වේ",
    "{} will no longer start when you log in": "ඔබ ඇතුළු වන විට {} තවදුරටත් ආරම්භ නොවේ",
    "Couldn't change {}: {}": "{0} වෙනස් කළ නොහැකි විය: {1}",

    # restore
    "Put things you moved to the Trash back where they were. Items deleted permanently can't be restored.":
        "කුණු බඳුනට දැමූ දේ තිබූ තැනටම නැවත දමන්න. ස්ථිරවම මැකූ දේ ප්‍රතිසාධනය කළ නොහැක.",
    "Open Trash": "කුණු බඳුන විවෘත කරන්න", "Empty Trash": "කුණු බඳුන හිස් කරන්න",
    "Trash is empty": "කුණු බඳුන හිස්ය", "There's nothing to restore.": "ප්‍රතිසාධනය කිරීමට කිසිවක් නැත.",
    "From {}": "{} වෙතින්", "moved to the Trash {}": "{} කුණු බඳුනට දැමුණි",
    "{} items in the Trash": "කුණු බඳුනේ අයිතම {}ක්", "{} item in the Trash": "කුණු බඳුනේ අයිතම {}ක්",
    "showing the newest {}": "අලුත්ම {}ක් පෙන්වයි",
    "Restored {}, {} couldn't be restored": "{0}ක් ප්‍රතිසාධනය කළා, {1}ක් කළ නොහැකි විය",
    "Restored {}. Scan again to update the lists": "{} ප්‍රතිසාධනය කළා. ලැයිස්තු යාවත්කාලීන කිරීමට නැවත පරීක්ෂා කරන්න",
    "Something else is already in its old place": "එය තිබූ තැන දැනටමත් වෙනත් දෙයක් ඇත",
    "Couldn't restore": "ප්‍රතිසාධනය කළ නොහැකි විය",

    # system info
    "Your computer at a glance. Nothing is changed here.": "ඔබේ පරිගණකය එක බැල්මකින්. මෙහිදී කිසිවක් වෙනස් නොවේ.",
    "System": "පද්ධතිය", "Running for": "ක්‍රියාත්මකව ඇති කාලය", "{} d {} h": "දින {0} පැය {1}",
    "{} h {} min": "පැය {0} විනාඩි {1}", "Processor": "ප්‍රොසෙසරය", "{} threads": "threads {}", "load {}": "භාරය {}",
    "Graphics": "ග්‍රැෆික්ස්", "Memory": "මතකය (RAM)", "{} of {} in use": "{1}න් {0}ක් භාවිතයේ", "Swap": "Swap",
    "Battery": "බැටරිය", "Discharging": "විසර්ජනය වෙමින්", "Charging": "ආරෝපණය වෙමින්", "Full": "පිරී ඇත",
    "Not charging": "ආරෝපණය නොවේ", "Hardware": "දෘඪාංග", "Storage": "ගබඩාව",
    "{} of {} used, {} free": "{1}න් {0}ක් භාවිතයි, {2}ක් හිස්",
    "System drive (/)": "පද්ධති ධාවකය (/)",

    # review dialog
    "Review & Clean": "පරීක්ෂා කර පිරිසිදු කරන්න",
    "Nothing changes until you choose an option below.": "පහත විකල්පයක් තෝරන තුරු කිසිවක් වෙනස් නොවේ.",
    "Risk check": "අවදානම් පරීක්ෂාව",
    "Checking for open apps and recent changes…": "විවෘත යෙදුම් සහ මෑත වෙනස්කම් පරීක්ෂා කරමින්…",
    "What will be cleaned": "පිරිසිදු වන දේ", "…and {} more, {}": "…සහ තවත් {0}ක්, {1}", "…and {} more": "…සහ තවත් {}ක්",
    "Move to Trash lets you restore items later, but the space is only freed after you empty the Trash.":
        "කුණු බඳුනට දැමූ දේ පසුව ප්‍රතිසාධනය කළ හැක, නමුත් ඉඩ නිදහස් වන්නේ කුණු බඳුන හිස් කළ පසුවයි.",
    "APT cache, system logs, Docker and emptying the Trash always run directly.":
        "APT හැඹිලිය, පද්ධති ලොග්, Docker සහ කුණු බඳුන හිස් කිරීම සැමවිටම කෙලින්ම සිදු වේ.",
    "Apps are uninstalled, not moved to the Trash. You can reinstall them from App Center.":
        "යෙදුම් අස්ථාපනය වේ, කුණු බඳුනට නොයයි. App Center වෙතින් ඒවා නැවත ස්ථාපනය කළ හැක.",
    "Cleaning…": "පිරිසිදු කරමින්…", "Dry run": "අත්හදා බැලීම", "Dry Run": "අත්හදා බලන්න",
    "Nothing was changed. This is what would happen.": "කිසිවක් වෙනස් නොවීය. සිදු වන්නේ මෙයයි.",
    "Back": "ආපසු", "Delete Permanently": "ස්ථිරවම මකන්න", "Move to Trash": "කුණු බඳුනට දමන්න",
    "Uninstall": "අස්ථාපනය කරන්න",
    "No risks found": "අවදානම් හමු නොවීය",
    "Nothing is in use by an open app or changed in the last few minutes.":
        "විවෘත යෙදුමක් කිසිවක් භාවිත නොකරයි, පසුගිය මිනිත්තු කිහිපයේ කිසිවක් වෙනස් වී නැත.",
    "{} items worth a second look.": "නැවත බැලිය යුතු අයිතම {}ක්.", "{} item worth a second look.": "නැවත බැලිය යුතු අයිතම {}ක්.",
    "Skip these items": "මෙම අයිතම මඟහරින්න", "Recommended": "නිර්දේශිතයි",
    "Running dry run…": "අත්හදා බලමින්…", "Would skip: flagged by the risk check": "මඟහරිනු ඇත: අවදානම් පරීක්ෂාවෙන් සලකුණු විය",
    "Nothing left to clean after skipping flagged items.": "සලකුණු කළ අයිතම මඟහැරිය පසු පිරිසිදු කිරීමට කිසිවක් ඉතිරි නැත.",
    "Delete permanently?": "ස්ථිරවම මකන්නද?",
    "{} items ({}) will be deleted and can't be recovered.": "අයිතම {0}ක් ({1}) මැකෙන අතර නැවත ලබා ගත නොහැක.",
    "{} item ({}) will be deleted and can't be recovered.": "අයිතම {0}ක් ({1}) මැකෙන අතර නැවත ලබා ගත නොහැක.",
    "Uninstall {} apps?": "යෙදුම් {}ක් අස්ථාපනය කරන්නද?", "Uninstall {} app?": "යෙදුම් {}ක් අස්ථාපනය කරන්නද?",
    "{} and {} more": "{0} සහ තවත් {1}ක්",
    "You may be asked for your password.": "ඔබේ මුරපදය ඉල්ලිය හැක.",
    "Remove {}?": "{} ඉවත් කරන්නද?", "Remove": "ඉවත් කරන්න", "Cancel": "අවලංගු කරන්න",
    "Moving to Trash…": "කුණු බඳුනට දමමින්…", "Finishing…": "අවසන් කරමින්…",

    # overview
    "disk used": "තැටිය භාවිතයි", "Used": "භාවිතයි", "Can free": "නිදහස් කළ හැක", "Free": "හිස්",
    "Scanning your computer…": "ඔබේ පරිගණකය පරීක්ෂා කරමින්…",
    "Scanning only reads. Nothing is changed.": "පරීක්ෂාව කියවීම පමණයි. කිසිවක් වෙනස් නොවේ.",
    "You can free up": "ඔබට නිදහස් කළ හැක", "Clean Safe Items…": "ආරක්ෂිත දේ පිරිසිදු කරන්න…",
    "Categories": "කාණ්ඩ", "Safety labels": "ආරක්ෂණ ලේබල", "Nothing found": "කිසිවක් හමු නොවීය",
    "{} used of {} · {} free": "{1}න් {0}ක් භාවිතයි · {2}ක් හිස්",
    "{} of that is marked Safe and can be cleaned right away. Check the rest by category.":
        "ඉන් {}ක් ආරක්ෂිත ලෙස සලකුණු කර ඇති අතර දැන්ම පිරිසිදු කළ හැක. ඉතිරිය කාණ්ඩ අනුව පරීක්ෂා කරන්න.",

    # activity log
    "Every scan and removal, newest first, with the reason when something was skipped or failed.":
        "සෑම පරීක්ෂාවක්ම සහ ඉවත් කිරීමක්ම, අලුත්ම ඒවා මුලින්, යමක් මඟහැරුණු හෝ අසාර්ථක වූ විට හේතුව සමඟ.",
    "Open File": "ගොනුව විවෘත කරන්න", "No activity yet.": "තවම ක්‍රියාකාරකම් නැත.",

    # scanning
    "Starting…": "අරඹමින්…", "Found {} so far": "මෙතෙක් {}ක් හමු විය", "{}…": "{}…",
    "Checking app caches and temp files": "යෙදුම් හැඹිලි සහ තාවකාලික ගොනු පරීක්ෂා කරමින්",
    "Checking package caches": "පැකේජ හැඹිලි පරීක්ෂා කරමින්", "Looking through your projects": "ඔබේ ව්‍යාපෘති පරීක්ෂා කරමින්",
    "Asking Docker": "Docker විමසමින්", "Looking for large files": "විශාල ගොනු සොයමින්",
    "Comparing files for duplicates": "අනුපිටපත් සඳහා ගොනු සසඳමින්", "Checking old downloads": "පැරණි බාගැනීම් පරීක්ෂා කරමින්",

    # after cleaning
    "Moved {} to the Trash": "{} කුණු බඳුනට දැමුවා", "Freed {}": "{} නිදහස් කළා", "Nothing was removed": "කිසිවක් ඉවත් නොකළා",
    "{} couldn't be removed": "{}ක් ඉවත් කළ නොහැකි විය", "View Log": "සටහන බලන්න",
    "Empty the Trash to free the space": "ඉඩ නිදහස් කිරීමට කුණු බඳුන හිස් කරන්න", "Undo": "අහෝසි කරන්න",
    "{} will always be skipped": "{} සැමවිටම මඟහරිනු ඇත",
    "Restored {} items": "අයිතම {}ක් ප්‍රතිසාධනය කළා", "Restored {} item": "අයිතම {}ක් ප්‍රතිසාධනය කළා",
    "{} couldn't be restored": "{}ක් ප්‍රතිසාධනය කළ නොහැකි විය",
    "Scan again to update the lists": "ලැයිස්තු යාවත්කාලීන කිරීමට නැවත පරීක්ෂා කරන්න",
    "Empty Trash?": "කුණු බඳුන හිස් කරන්නද?",
    "Everything in the Trash, including items you moved there earlier, will be deleted permanently and can't be recovered.":
        "කලින් දැමූ දේ ද ඇතුළුව කුණු බඳුනේ සියල්ල ස්ථිරවම මැකෙන අතර නැවත ලබා ගත නොහැක.",

    # preferences
    "Choose your projects folder": "ඔබේ ව්‍යාපෘති ෆෝල්ඩරය තෝරන්න",
    "Projects folder changed. Scanning again…": "ව්‍යාපෘති ෆෝල්ඩරය වෙනස් කළා. නැවත පරීක්ෂා කරමින්…",
    "General": "සාමාන්‍ය", "Scanning": "පරීක්ෂාව", "Changes apply to the next scan.": "වෙනස්කම් ඊළඟ පරීක්ෂාවේදී යෙදේ.",
    "Projects folder": "ව්‍යාපෘති ෆෝල්ඩරය", "Change…": "වෙනස් කරන්න…",
    "Large file size": "විශාල ගොනු ප්‍රමාණය", "Files bigger than this many MB": "මෙම MB ගණනට වඩා විශාල ගොනු",
    "Old downloads": "පැරණි බාගැනීම්", "Not opened for this many days": "මෙතරම් දින ගණනක් විවෘත නොකළ",
    "Idle projects": "අක්‍රිය ව්‍යාපෘති", "Not worked on for this many days counts as old": "මෙතරම් දින ගණනක් වැඩ නොකළ ඒවා පැරණි ලෙස සැලකේ",
    "Always skip": "සැමවිටම මඟහරින්න",
    "Never shown in scans and never cleaned. You can also use the skip button next to any item.":
        "පරීක්ෂාවල කිසිදා නොපෙන්වයි, කිසිදා පිරිසිදු නොකරයි. ඕනෑම අයිතමයක් අසල ඇති මඟහැරීමේ බොත්තම ද භාවිත කළ හැක.",
    "Add a folder": "ෆෝල්ඩරයක් එක් කරන්න", "Nothing skipped yet": "තවම කිසිවක් මඟහැර නැත",
    "Stop skipping this": "මෙය මඟහැරීම නවත්වන්න", "Removed. Scan again to see what it holds.": "ඉවත් කළා. එහි ඇති දේ බැලීමට නැවත පරීක්ෂා කරන්න.",
    "Choose a folder to skip": "මඟහැරිය යුතු ෆෝල්ඩරයක් තෝරන්න",
    "Preferences saved. Scan again to apply them.": "සැකසුම් සුරැකුණා. ඒවා යෙදීමට නැවත පරීක්ෂා කරන්න.",
    "Language": "භාෂාව", "Automatic": "ස්වයංක්‍රීය",
    "Restart Clean Factory to use the new language": "නව භාෂාව භාවිත කිරීමට Clean Factory නැවත අරඹන්න",

    # about
    "Frees space on Ubuntu by cleaning caches, temp files and old project output. Always asks before removing anything.":
        "හැඹිලි, තාවකාලික ගොනු සහ පැරණි ව්‍යාපෘති ප්‍රතිදාන පිරිසිදු කර Ubuntu හි ඉඩ නිදහස් කරයි. "
        "ඕනෑම දෙයක් ඉවත් කිරීමට පෙර සැමවිටම විමසයි.",
    "Built with": "නිර්මාණය කළේ",

    # time
    "just now": "දැන්මම", "{} hours ago": "පැය {}කට පෙර", "{} hour ago": "පැය {}කට පෙර",
    "{} days ago": "දින {}කට පෙර", "{} day ago": "දින {}කට පෙර", "{} weeks ago": "සති {}කට පෙර",
    "{} week ago": "සති {}කට පෙර", "{} months ago": "මාස {}කට පෙර", "{} month ago": "මාස {}කට පෙර",
    "{} years ago": "වසර {}කට පෙර", "{} year ago": "වසර {}කට පෙර",

    # items (engine)
    "Thumbnails": "සිඟිති රූ", "Font cache": "අකුරු හැඹිලිය", "Graphics shader cache": "ග්‍රැෆික්ස් shader හැඹිලිය",
    "GNOME search index": "GNOME සෙවුම් සුචිය", "Browsers for Playwright": "Playwright සඳහා බ්‍රවුසර", "IDE indexes": "IDE සුචි",
    "{}, downloaded again when needed": "{}, අවශ්‍ය විට නැවත බාගනී",
    "App cache, rebuilt automatically": "යෙදුම් හැඹිලිය, ස්වයංක්‍රීයව නැවත හැදේ",
    "Trash": "කුණු බඳුන", "Files you already deleted. Emptying is permanent": "ඔබ දැනටමත් මැකූ ගොනු. හිස් කිරීම ස්ථිරයි",
    "Temporary file in {}, last changed {}": "{0} හි තාවකාලික ගොනුවකි, අවසන් වරට වෙනස් වූයේ {1}",
    "Crash report": "බිඳවැටීම් වාර්තාව", "APT package cache": "APT පැකේජ හැඹිලිය",
    "Downloaded .deb installers. Needs your password": "බාගත් .deb ස්ථාපක. ඔබේ මුරපදය අවශ්‍යයි",
    "Old snap versions": "පැරණි snap අනුවාද",
    "{} older versions kept after updates. Needs your password": "යාවත්කාලීන කිරීම්වලින් පසු තබාගත් පැරණි අනුවාද {}ක්. ඔබේ මුරපදය අවශ්‍යයි",
    "{} older version kept after updates. Needs your password": "යාවත්කාලීන කිරීම්වලින් පසු තබාගත් පැරණි අනුවාද {}ක්. ඔබේ මුරපදය අවශ්‍යයි",
    "Removes: {}": "ඉවත් කරයි: {}", "System logs": "පද්ධති ලොග්",
    "Keeps the newest 100 MB. Needs your password": "අලුත්ම 100 MB තබා ගනී. ඔබේ මුරපදය අවශ්‍යයි",
    "downloaded again by {} when needed": "අවශ්‍ය විට {} මගින් නැවත බාගනී",
    "Last worked on {}": "අවසන් වරට වැඩ කළේ {}", "Project": "ව්‍යාපෘතිය",
    "no lockfile, may install newer versions": "lockfile නැත, අලුත් අනුවාද ස්ථාපනය විය හැක",
    "no requirements or lockfile found": "requirements හෝ lockfile හමු නොවීය",
    "may hold release files you shipped": "ඔබ නිකුත් කළ release ගොනු තිබිය හැක",
    "still in active use": "තවමත් භාවිතයේ", "uncommitted Git changes": "commit නොකළ Git වෙනස්කම්",
    "Recreate with: {}": "නැවත සාදන්න: {}", "Runs: {}": "ධාවනය කරයි: {}",
    "rebuilt automatically": "ස්වයංක්‍රීයව නැවත හැදේ", "rebuilt automatically by Gradle": "Gradle මගින් ස්වයංක්‍රීයව නැවත හැදේ",
    "reinstall packages by hand": "පැකේජ අතින් නැවත ස්ථාපනය කරන්න", "run your tests again": "ඔබේ tests නැවත ධාවනය කරන්න",
    "Docker isn't installed.": "Docker ස්ථාපනය කර නැත.",
    "Docker isn't running, or you don't have permission to use it.": "Docker ධාවනය නොවේ, නැතහොත් එය භාවිතයට ඔබට අවසර නැත.",
    "Docker cleanup is only in the full version (.deb): {}": "Docker පිරිසිදු කිරීම ඇත්තේ සම්පූර්ණ අනුවාදයේ (.deb) පමණි: {}",
    "Build cache": "Build හැඹිලිය", "Layers from earlier builds, recreated on the next build": "කලින් builds වල layers, ඊළඟ build එකේදී නැවත හැදේ",
    "Unused images": "භාවිත නොවන images", "Images no container uses. Pulled again when needed": "කිසිදු container එකක් භාවිත නොකරන images. අවශ්‍ය විට නැවත ලබා ගනී",
    "Stopped containers": "නැවැත්වූ containers", "Containers that aren't running, and their changes": "ධාවනය නොවන containers සහ ඒවායේ වෙනස්කම්",
    "Unused volumes": "භාවිත නොවන volumes", "May hold databases or other data you need": "ඔබට අවශ්‍ය databases හෝ වෙනත් දත්ත තිබිය හැක",
    "Docker volumes often hold database data. Removing unused volumes can't be undone.":
        "Docker volumes බොහෝ විට database දත්ත දරයි. භාවිත නොවන volumes ඉවත් කිරීම අහෝසි කළ නොහැක.",
    "same as {}, which is kept": "{} ට සමානයි, එය තබා ගනී",
    "Last opened {}": "අවසන් වරට විවෘත කළේ {}", "Never opened": "කිසිදා විවෘත කර නැත",
    "Last use unknown": "අවසන් භාවිතය නොදනී", "Restart Now": "දැන් නැවත අරඹන්න",
    "Reinstall from App Center. Your settings are kept as a snapshot for 31 days":
        "App Center වෙතින් නැවත ස්ථාපනය කරන්න. ඔබේ සැකසුම් දින 31ක් snapshot එකක් ලෙස තබා ගනී",
    "Reinstall from App Center or Flathub. Your settings in ~/.var/app stay":
        "App Center හෝ Flathub වෙතින් නැවත ස්ථාපනය කරන්න. ~/.var/app හි ඔබේ සැකසුම් ඉතිරි වේ",
    "Managing installed apps is only in the full version (.deb): {}":
        "ස්ථාපිත යෙදුම් කළමනාකරණය ඇත්තේ සම්පූර්ණ අනුවාදයේ (.deb) පමණි: {}",
    "{} is running and may be using this. Quit it first": "{} ධාවනය වන අතර මෙය භාවිත කරමින් සිටිය හැක. පළමුව එය වසන්න",
    "Changed in the last few minutes": "පසුගිය මිනිත්තු කිහිපයේ වෙනස් විය",
    "Personal file. Check it's really unwanted": "පුද්ගලික ගොනුවකි. ඇත්තටම අනවශ්‍ය දැයි පරීක්ෂා කරන්න",
    "The copy that should be kept is also selected": "තබා ගත යුතු පිටපත ද තෝරා ඇත",
    "Kept, because the other copy is being removed too": "තබා ගත්තා, මන්ද අනෙක් පිටපත ද ඉවත් කෙරේ",
    "Would run": "ධාවනය කරනු ඇත", "Would move to Trash": "කුණු බඳුනට දමනු ඇත", "Would delete": "මකනු ඇත",
    "Done": "අවසන්", "Failed": "අසාර්ථකයි", "Exited with code {} (cancelled?)": "කේතය {} සමඟ නතර විය (අවලංගු කළාද?)",
    "Couldn't move to Trash": "කුණු බඳුනට දැමිය නොහැකි විය", "Already gone": "දැනටමත් නැත",
    "Outside the folders Clean Factory may touch": "Clean Factory හට ස්පර්ශ කළ හැකි ෆෝල්ඩරවලින් පිටත",
    "Protected folder": "ආරක්ෂිත ෆෝල්ඩරයකි", "Holds keys or passwords": "යතුරු හෝ මුරපද දරයි",
}

if __name__ == "__main__":
    LANG = "si"
    assert _("Overview") == "සාරාංශය"
    assert _("Last opened 4 days ago") == "අවසන් වරට විවෘත කළේ දින 4කට පෙර", _("Last opened 4 days ago")
    assert _("~/a · Last worked on 2 weeks ago · uncommitted Git changes") == \
        "~/a · අවසන් වරට වැඩ කළේ සති 2කට පෙර · commit නොකළ Git වෙනස්කම්"
    assert _("3 of 10 items · 1.2 GB") == "අයිතම 10න් 3ක් · 1.2 GB"
    assert _("node_modules") == "node_modules"
    assert _("384.0 GB of 501.8 GB used, 117.8 GB free · ext4 · /dev/sda") == \
        "501.8 GBන් 384.0 GBක් භාවිතයි, 117.8 GBක් හිස් · ext4 · /dev/sda"
    LANG = "en"
    assert _("Overview") == "Overview"
    print("si self-check ok")
