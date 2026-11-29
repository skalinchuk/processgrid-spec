# lab-records

A small package that the worked example [`sample-reception`](../sample-reception/README.md) depends on. It holds no manifests: its descriptor [`processgrid.yaml`](processgrid.yaml) declares the connection type `lab-records/lims`, whose configuration schema is the file [`types/lims-configuration.schema.json`](types/lims-configuration.schema.json), and the effect `lab-records/request.register`. It depends on no package, so its lockfile pins nothing.

Its package digest, which the lockfile of `sample-reception` records, covers this file too: a change to any file of the package gives it another digest.
