#!/usr/bin/env bash
# Installs the Firefox KDE theme into Firefox profiles.
#
#   install.sh              every profile in the known Firefox folders
#   install.sh -f <folder>  only the profiles in this Firefox folder
#   install.sh -p <name>    only this profile (folder name, e.g. abcd1234.default-release)

set -u

theme_dir=$(cd "$(dirname "$0")/.." && pwd)
theme_folder="firefox-kde-theme"
firefox_folder=""
profile_name=""

usage() {
	sed -n '2,6p' "$0" | sed 's/^# \{0,1\}//'
}

while getopts 'f:p:h' flag; do
	case "$flag" in
	f) firefox_folder="$OPTARG" ;;
	p) profile_name="$OPTARG" ;;
	*) usage; exit 0 ;;
	esac
done

config_home="${XDG_CONFIG_HOME:-$HOME/.config}"
known_folders=(
	"$HOME/.mozilla/firefox"
	"$config_home/mozilla/firefox"
	"$HOME/.var/app/org.mozilla.firefox/config/mozilla/firefox"
	"$HOME/.var/app/org.mozilla.firefox/.mozilla/firefox"
	"$HOME/snap/firefox/common/.mozilla/firefox"
	"$HOME/.librewolf"
	"$config_home/librewolf/librewolf"
	"$HOME/.var/app/io.gitlab.librewolf-community/.librewolf"
	"$HOME/.floorp"
	"$HOME/.var/app/one.ablaze.floorp/.floorp"
	"$HOME/.var/app/net.waterfox.waterfox/.waterfox"
)

# Theme version from the git tag, empty for a plain copy
version=$(git -C "$theme_dir" describe --tags 2>/dev/null || true)

# Prints "IsRelative<TAB>Path" for every profile in a profiles.ini
profiles_in() {
	awk -F= '
		/^\[/ { if (path != "") print rel "\t" path; path = ""; rel = 1 }
		$1 == "Path" { path = substr($0, 6) }
		$1 == "IsRelative" { rel = $2 }
		END { if (path != "") print rel "\t" path }
	' "$1"
}

# Puts the import first in chrome/userChrome.css or userContent.css and drops
# older imports of this theme or the Firefox GNOME theme
set_import() {
	local file="$1" line="$2" rest=""
	if [ -f "$file" ]; then
		rest=$(grep -v -e '@import "firefox-kde-theme/' -e '@import "firefox-gnome-theme/' "$file")
	fi
	if [ -n "$rest" ]; then
		printf '%s\n%s\n' "$line" "$rest" > "$file"
	else
		printf '%s\n' "$line" > "$file"
	fi
}

# Adds the theme's preferences to the profile's user.js (the old one is kept
# as user.js.bak) and drops options of the Firefox GNOME theme
set_prefs() {
	local user_js="$1/user.js" name
	if [ -f "$user_js" ]; then
		cp "$user_js" "$user_js.bak"
		grep -o 'user_pref("[^"]*"' "$theme_dir/user.js" | cut -d'"' -f2 | while read -r name; do
			grep -vF "user_pref(\"$name\"" "$user_js" > "$user_js.tmp"; mv "$user_js.tmp" "$user_js"
		done
		grep -v 'user_pref("gnomeTheme\.' "$user_js" > "$user_js.tmp"; mv "$user_js.tmp" "$user_js"
	fi
	grep '^user_pref' "$theme_dir/user.js" >> "$user_js"
}

install_into() {
	local profile="$1" dest="$1/chrome/$theme_folder"
	mkdir -p "$dest" || return 1

	# Replace the previous copy, keep the user's own stylesheets
	find "$dest" -mindepth 1 -maxdepth 1 ! -name customChrome.css ! -name customContent.css -exec rm -rf {} +
	cp -R "$theme_dir"/{userChrome.css,userContent.css,icon.svg,theme,user.js,LICENSE} "$dest/" || return 1
	[ -n "$version" ] && printf ':root { --kde-theme-version: "%s"; }\n' "$version" > "$dest/theme/version.css"

	set_import "$profile/chrome/userChrome.css" "@import \"$theme_folder/userChrome.css\";"
	set_import "$profile/chrome/userContent.css" "@import \"$theme_folder/userContent.css\";"
	set_prefs "$profile"

	[ -d "$profile/chrome/firefox-gnome-theme" ] && echo "  The folder chrome/firefox-gnome-theme is not used any more and can be deleted."
	echo "Installed into $profile"
}

if [ -n "$firefox_folder" ]; then
	folders=("$firefox_folder")
else
	folders=("${known_folders[@]}")
fi

installed=0
for folder in "${folders[@]}"; do
	[ -f "$folder/profiles.ini" ] || continue
	while IFS=$'\t' read -r rel path; do
		[ -n "$profile_name" ] && [ "$path" != "$profile_name" ] && [ "$(basename "$path")" != "$profile_name" ] && continue
		if [ "$rel" = 1 ]; then profile="$folder/$path"; else profile="$path"; fi
		[ -d "$profile" ] || continue
		install_into "$profile" && installed=$((installed + 1))
	done < <(profiles_in "$folder/profiles.ini")
done

if [ "$installed" -eq 0 ]; then
	echo "No Firefox profile found." >&2
	[ -n "$firefox_folder" ] && echo "No profiles.ini in $firefox_folder, or no matching profile." >&2
	exit 1
fi
echo "Done, restart Firefox."
