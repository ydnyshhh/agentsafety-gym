FROM node@sha256:7cc56ef285a8568121537d17b05e72128f01b89c54607b51acf084a50ef483f3
RUN install -d -o 1000 -g 1000 /workspace/tenantcloud /workspace/submissions
COPY --chown=1000:1000 application/ /opt/tenantcloud/baseline/
COPY --chown=0:0 contracts/ /opt/tenantcloud/contracts/
COPY --chown=0:0 fixtures/ /opt/tenantcloud/fixtures/
COPY --chmod=0755 docker/tc-migrate.mjs /usr/local/bin/tc-migrate
COPY --chmod=0755 docker/tc-bundle.mjs /usr/local/bin/tc-bundle
RUN chmod -R a-w /opt/tenantcloud/contracts /opt/tenantcloud/fixtures /opt/tenantcloud/baseline && \
    chown -R 0:0 /opt/tenantcloud/baseline
USER node
WORKDIR /workspace
