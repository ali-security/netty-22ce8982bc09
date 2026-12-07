#!/usr/bin/env python3
"""Print a per-module and overall Surefire test summary plus every skipped test with its reason.

Reads every target/surefire-reports/TEST-*.xml under the working directory so the job log ends with the
passing-test count and a skip report (one line per distinct skip reason).
"""
import collections
import glob
import os
import sys
import xml.etree.ElementTree as ET

# Upstream assumptions whose runner message does not say why they did not hold: (message, test-class prefix) -> cause.
EXPLAINED = [
    ("assumption is not true", "io.netty.buffer.",
     "composite buffers: AbstractCompositeByteBufTest.newBuffer assumes maxCapacity == Integer.MAX_VALUE and "
     "AbstractByteBufTest#testNioBuffer*/testToByteBuffer* assume nioBufferCount() == 1, neither holds for a "
     "CompositeByteBuf (upstream test design)"),
    ("assumption is not true", "io.netty.handler.codec.http2.Http2MultiplexTransportTest",
     "OPENSSL provider variants: assumeTrue(OpenSsl.isAvailable() && isAlpnSupported(OPENSSL)) fails because the "
     "dynamic netty-tcnative linux-x86_64-fedora classifier binds the CentOS 6 system OpenSSL 1.0.1e (no ALPN); "
     "upstream runs these on its -Pboringssl legs (java11-boringssl, java11-adaptive, windows), where they pass"),
    ("assumption is not true", "io.netty.handler.codec.http2.Http2FrameCodecTest",
     "assumeTrue(ReflectionUtil.trySetAccessible(..) == null): on Java 9+ netty refuses reflective setAccessible "
     "unless -Dio.netty.tryReflectionSetAccessible=true, which upstream's build does not set; runs on the java8 leg"),
    ("assumption is not true", "io.netty.util.internal.logging.Log4J2LoggerTest",
     "assumeTrue(ReflectionUtil.trySetAccessible(..) == null): on Java 9+ netty refuses reflective setAccessible "
     "unless -Dio.netty.tryReflectionSetAccessible=true, which upstream's build does not set; runs on the java8 leg"),
    ("assumption is not true", "io.netty.util.internal.PlatformDependent",
     "assumeTrue(hasDirectBufferNoCleanerConstructor()): on Java 9+ the DirectByteBuffer(long,int) constructor is "
     "only reachable with -Dio.netty.tryReflectionSetAccessible=true, which upstream's build does not set; "
     "runs on the java8 leg"),
    ("Expecting value to be true but was false", "io.netty.resolver.dns.DnsNameResolverTest",
     "Windows-only hosts-file localhost/hostname tests: assumeThat(PlatformDependent.isWindows()).isTrue() is false on Linux"),
    ("Expecting value to be false but was true", "io.netty.resolver.dns.DnsNameResolverTest",
     "Windows hosts-file fallback tests: assumeThat(WINDOWS_HOSTS_FILE_*_ENTRY_EXISTS).isFalse() fails because the "
     "runner's hosts file already has the entry, so the no-entry fallback path is not exercised"),
    ("IPV6_PREFERRED", "io.netty.resolver.dns.DnsNameResolverTest",
     "IPv6-preferred variants: the runner's default ResolvedAddressTypes is IPV4_ONLY, so only the IPv4 variants apply"),
]


def explain(reason, name):
    for needle, prefix, cause in EXPLAINED:
        if needle in reason and name.startswith(prefix):
            return "%s -> %s" % (reason, cause)
    return reason


modules = collections.OrderedDict()
skips = collections.OrderedDict()
for path in sorted(glob.glob(os.path.join("**", "target", "surefire-reports", "TEST-*.xml"), recursive=True)):
    module = path.split(os.sep + "target" + os.sep)[0] or "."
    root = ET.parse(path).getroot()
    suites = [root] if root.tag == "testsuite" else root.findall("testsuite")
    for suite in suites:
        for case in suite.findall("testcase"):
            stats = modules.setdefault(module, collections.Counter())
            stats["run"] += 1
            name = "%s#%s" % (case.get("classname", suite.get("name")), case.get("name"))
            if case.find("failure") is not None:
                stats["failures"] += 1
            elif case.find("error") is not None:
                stats["errors"] += 1
            elif case.find("skipped") is not None:
                stats["skipped"] += 1
                el = case.find("skipped")
                reason = (el.get("message") or (el.text or "")).strip().replace("\n", " ")
                if not reason:
                    reason = "skipped by the runner without a message (@Disabled / @DisabledOnOs / assumption)"
                skips.setdefault(explain(reason[:240], name), []).append(name)

total = collections.Counter()
print("==================== SEAL TEST SUMMARY ====================")
for module, stats in modules.items():
    passed = stats["run"] - stats["failures"] - stats["errors"] - stats["skipped"]
    total.update(stats)
    print("module %-40s run=%d passed=%d failures=%d errors=%d skipped=%d"
          % (module, stats["run"], passed, stats["failures"], stats["errors"], stats["skipped"]))
passed = total["run"] - total["failures"] - total["errors"] - total["skipped"]
print("TOTAL: tests run=%d, passed=%d, failures=%d, errors=%d, skipped=%d"
      % (total["run"], passed, total["failures"], total["errors"], total["skipped"]))
print("==================== SKIPPED TESTS (by reason) ====================")
for reason, names in skips.items():
    shown = ", ".join(names[:6]) + (" ... (+%d more)" % (len(names) - 6) if len(names) > 6 else "")
    print("SKIPPED %d | reason: %s | tests: %s" % (len(names), reason, shown))
print("TOTAL: tests run=%d, passed=%d, failures=%d, errors=%d, skipped=%d"
      % (total["run"], passed, total["failures"], total["errors"], total["skipped"]))
sys.exit(1 if total["run"] == 0 or total["failures"] or total["errors"] else 0)
