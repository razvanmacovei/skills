"""The invented organisation, tracker and repositories of the tests. Imported before anything of app/ or bridge/."""
import os

os.environ.update(
    OW_CONFIG=os.devnull, OW_WORKSPACE="/work", OW_GITHUB_ORG="example", OW_TRACKER_URL="https://tracker.example.com/browse/",
    OW_REPOS="shop-ui,shop-api,shop-jobs,shop-core,shop-deploy,shop-charts",
    OW_REPO_ALIASES="web-ui=shop-ui,api-svc=shop-api,job-svc=shop-jobs,ui=shop-ui,api=shop-api,job=shop-jobs,deploy=shop-deploy")
