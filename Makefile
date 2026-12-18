.build/helper: native/*.swift
	mkdir -p .build
	swiftc -parse-as-library -O native/*.swift -o $@
