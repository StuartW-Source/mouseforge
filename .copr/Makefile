# Fedora COPR, "SCM" source with the "make srpm" method: builds the source RPM from this checkout.
# COPR runs: make -f .copr/Makefile srpm outdir=<dir> spec=<spec>
SPEC ?= packaging/fedora/mouseforge.spec
outdir ?= $(CURDIR)

srpm:
	dnf -y install git rpm-build
	git config --global --add safe.directory '*'
	version=$$(rpmspec -q --qf '%{version}\n' --srpm $(SPEC)); \
	git archive --format=tar.gz --prefix=mouseforge-$$version/ -o $(outdir)/mouseforge-$$version.tar.gz HEAD; \
	rpmbuild -bs $(SPEC) --define "_sourcedir $(outdir)" --define "_srcrpmdir $(outdir)"
