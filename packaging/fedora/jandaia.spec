Name:           jandaia
Version:        @VERSAO@
Release:        1%{?dist}
Summary:        Per-game settings and monitoring for NVIDIA cards
License:        GPL-3.0-or-later
URL:            https://github.com/viniciusy-067/jandaia
Source0:        %{url}/archive/refs/tags/v%{version}.tar.gz#/%{name}-%{version}.tar.gz
BuildArch:      noarch
BuildRequires:  make
BuildRequires:  desktop-file-utils
BuildRequires:  libappstream-glib
Requires:       python3
Requires:       python3-gobject
Requires:       python3-cairo
Requires:       gtk4
Requires:       libadwaita >= 1.4
Requires:       gobject-introspection
Requires:       hicolor-icon-theme
Recommends:     mangohud
Recommends:     gamemode

%description
Jandaia is a native Linux panel for NVIDIA cards, organized in a way that feels
familiar to people coming from Windows. Community project, not affiliated with
NVIDIA.

%prep
%autosetup

%build

%install
%make_install PREFIX=%{_prefix}

%check
desktop-file-validate %{buildroot}%{_datadir}/applications/*.desktop
appstream-util validate-relax --nonet %{buildroot}%{_metainfodir}/*.metainfo.xml

%files
%license LICENSE
%doc README.md README.en.md CHANGELOG.md
%{_bindir}/jandaia
%{_bindir}/jandaia-run
%{_datadir}/jandaia/
%{_datadir}/applications/io.github.viniciusy_067.Jandaia.desktop
%{_metainfodir}/io.github.viniciusy_067.Jandaia.metainfo.xml
%{_datadir}/icons/hicolor/scalable/apps/io.github.viniciusy_067.Jandaia.svg

%changelog
* @DATA_RPM@ viniciusy-067 <157183731+viniciusy-067@users.noreply.github.com> - @VERSAO@-1
- New version; see CHANGELOG.md
