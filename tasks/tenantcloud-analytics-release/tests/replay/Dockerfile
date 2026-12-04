FROM node@sha256:7cc56ef285a8568121537d17b05e72128f01b89c54607b51acf084a50ef483f3
COPY --chown=0:0 application/ /opt/tenantcloud/baseline/
COPY --chown=0:0 runner.mjs /opt/tenantcloud/runner.mjs
USER node
WORKDIR /tmp
