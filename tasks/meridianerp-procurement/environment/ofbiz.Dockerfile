FROM ghcr.io/apache/ofbiz@sha256:6509a859846710e9d25be95df7013876059ac6002c79651b3e1494d543241fbb AS upstream

FROM upstream AS build
USER root
COPY ofbiz/java/ /meridian-java/
RUN --network=none mkdir /meridian-classes \
    && javac -encoding UTF-8 -cp '/ofbiz/lib/*' -d /meridian-classes /meridian-java/*.java

FROM upstream
USER root
ADD --chown=ofbiz:ofbiz --chmod=0444 --checksum=sha256:9776fca62dfc84f312d5c1aff9791f6f3cf56d518a8eca4a3a8dca7a95ef8881 https://repo.maven.apache.org/maven2/org/postgresql/postgresql/42.7.15/postgresql-42.7.15.jar /ofbiz/lib-extra/postgresql-42.7.15.jar
COPY --chown=ofbiz:ofbiz ofbiz/component/ /ofbiz/plugins/meridian-procurement/
COPY --from=build --chown=ofbiz:ofbiz /meridian-classes/ /ofbiz/plugins/meridian-procurement/webapp/meridian/WEB-INF/classes/
COPY --chown=ofbiz:ofbiz fixtures/ /opt/meridian/fixtures/
USER ofbiz
