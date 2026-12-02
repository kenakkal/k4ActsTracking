#
# Copyright (c) 2020-2024 Key4hep-Project.
#
# This file is part of Key4hep.
# See https://key4hep.github.io/key4hep-doc/ for further info.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#

"""
ACTS (k4ActsTracking) tracking for ALFA, built with make_multipass_tracking from
k4ActsTracking/test/options/_ckf_helpers.py (copy that file next to this one).

Every pass runs  CKF -> GreedyAmbiguityResolutionAlg ; later passes only see the hits
not used by earlier passes. The final collection is ACTSTracks.

Passes (env ACTS_SEED_IN, comma-separated, run in that order):
  otbar      (default) seed on the inner two OTBar double layers, where the ~1 m lever arm
             measures the momentum, then two-way CKF: outward through the outer OTBar,
             then back inward through the VTX to the IP.
  vtx        seed in the VTX (the setup of the first test, plus ambiguity resolution and an
             absolute q/p seed error, since VTX seeds can't measure the momentum of a stiff track).
  otbar,vtx  both: VTX pass on the hits the OTBar pass left (e.g. forward muons).

Other env overrides:
  ACTS_INPUT, ACTS_OUTPUT, ACTS_NEVT, ACTS_DUMP_OBJ   as before
  ACTS_TWOWAY=0            switch off the two-way CKF in the otbar pass (to see what it adds)
  ACTS_VTX_QOP_ERR=<1/GeV> absolute q/p error for VTX seeds (default 0.1/GeV; 0 = old behaviour)
  ACTS_DEBUG=1             DEBUG output for the CKF algorithms (big logs; use with ACTS_NEVT)

Run it via :
    ACTS_SEED_IN=otbar     ACTS_OUTPUT=otbar.root     k4run ALFA_CKFTracking_multipass.py
    ACTS_SEED_IN=otbar ACTS_TWOWAY=0 ACTS_OUTPUT=otbar_oneway.root k4run ALFA_CKFTracking_multipass.py
    ACTS_SEED_IN=vtx       ACTS_OUTPUT=vtx_qop.root   k4run ALFA_CKFTracking_multipass.py
    ACTS_SEED_IN=otbar,vtx ACTS_OUTPUT=two_pass.root  k4run ALFA_CKFTracking_multipass.py


All lengths in mm, momenta in MeV for SeedFinding_MinPt.
"""
import os
import sys

from Gaudi.Configuration import INFO, DEBUG
from k4FWCore import ApplicationMgr, IOSvc
from Configurables import EventDataSvc, GeoSvc, ActsGeoSvc, CollectionMerger

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _ckf_helpers import CKFPass, make_multipass_tracking  # noqa: E402

tag = "Single_MuonMinus_100GeV_MDI_ECAL_TRACKER_VTX_matchedtoALFASteeringFile_nighlty"
digiDir = "/afs/cern.ch/user/k/kenakkal/k4Reco/k4Reco/DDPlanarDigi"

# ------------------------------------------------------------------ services
eds = EventDataSvc("EventDataSvc")

geoservice = GeoSvc("GeoSvc")
geoservice.detectors = ["/afs/cern.ch/user/k/kenakkal/ALFA-config/FCCee/ALFA/compact/ALFA_o1_v00/ALFA_o1_v00.xml"]
geoservice.OutputLevel = INFO
geoservice.EnableGeant4Geo = False

actsgeoservice = ActsGeoSvc("ActsGeoSvc")
actsgeoservice.BuildCaloSurfaces = False   # tracker only for now
actsgeoservice.MaterialMapFile = ""        # no material map yet
actsgeoservice.UseDD4hepBField = False     # constant field, taken from DD4hep at the origin
actsgeoservice.DumpVisualization = os.environ.get("ACTS_DUMP_OBJ", "0") == "1"
actsgeoservice.ObjVisFileName = f"alfaActsGeometry_{tag}.obj"
actsgeoservice.OutputLevel = INFO

iosvc = IOSvc()
iosvc.Input = os.environ.get("ACTS_INPUT", f"{digiDir}/alfaTrackerDigi_{tag}.root")
iosvc.Output = os.environ.get("ACTS_OUTPUT", f"alfaTrackerACTSTracking_{tag}.root")

# ------------------------------------------------------------------ hit mergers
hitMerger = CollectionMerger("MergeTrackerHits")
hitMerger.InputCollections = ["VTXDigiHits", "OTBarDigiHits"]
hitMerger.OutputCollection = "AllTrackerHits"

relMerger = CollectionMerger("MergeTrackerHitRelations")
relMerger.InputCollections = ["VTXHitRelations", "OTBarHitRelations"]   # same order as the hits
relMerger.OutputCollection = "AllTrackerHitRelations"

# ------------------------------------------------------------------ settings shared by all passes
COMMON = dict(
    RunCKF=True,
    CKF_Chi2CutOff=30,                 # CLD tuned value (the first test used 10)
    CKF_NumMeasurementsCutOff=1,       # best hit per surface
    TrackSelector_MinMeasurements=4,
    SeedFinding_SigmaScattering=50,
    SeedFinding_RadLengthPerSeed=0.1,
    ExtrapolateToCalo=False,           # no calo surfaces built
    OutputLevel=DEBUG if os.environ.get("ACTS_DEBUG", "0") == "1" else INFO,
)

# Seeding grid condition (k4ActsTracking CLD options): pT / (0.3 B) >= RMax / 2,
# i.e. at 3 T:  MinPt [GeV] >= 0.45 * RMax [m].

PASS_DEFS = {
    # Inner two OTBar double layers = readout IDs 0-7, r ~ 0.77-0.95 m; bottom/top sensors ~50 mm apart.
    "otbar": lambda: CKFPass(
        "OTBar",
        ["system:3,layer:0|1|2|3|4|5|6|7"],
        dict(
            SeedFinding_RMax=1000,
            SeedFinding_ZMax=1400,
            SeedFinding_DeltaRMin=20,
            SeedFinding_DeltaRMax=300,
            SeedFinding_MinPt=1000,            # grid needs >= 450 MeV at RMax = 1 m
            # seeds are extrapolated ~0.8 m to the beam line: d0/z0 cuts much looser than for VTX seeds
            SeedFinding_ImpactMax=20,
            SeedFinding_CollisionRegion=150,
            DoTwoWayCKF=os.environ.get("ACTS_TWOWAY", "1") == "1",
        ),
    ),
    # VTX, r ~ 13-36 mm. Layers 1 and 2 are only ~5 mm apart in r, so DeltaRMin = 3.
    "vtx": lambda: CKFPass(
        "VTX",
        ["system:2"],
        dict(
            SeedFinding_RMax=50,
            SeedFinding_ZMax=300,
            SeedFinding_DeltaRMin=3,
            SeedFinding_DeltaRMax=30,
            SeedFinding_MinPt=500,
            SeedFinding_ImpactMax=3,
            SeedFinding_CollisionRegion=6,
            # A VTX triplet can't measure the curvature of a stiff track, so don't let the CKF
            # trust the seed's q/p to 25 %: add an absolute error (ACTS units, 1/GeV).
            InitialTrackError_QOverP=float(os.environ.get("ACTS_VTX_QOP_ERR", "0.1")),
        ),
    ),
}

seed_in = [s.strip() for s in (os.environ.get("ACTS_SEED_IN") or "otbar").split(",") if s.strip()]
unknown = [s for s in seed_in if s not in PASS_DEFS]
if not seed_in or unknown:
    raise ValueError(f"ACTS_SEED_IN must be a comma-separated list of {list(PASS_DEFS)}, got {seed_in}")
passes = [PASS_DEFS[s]() for s in seed_in]
print(f"ALFA ACTS tracking: passes {[p.name for p in passes]}")

tracking_algs = make_multipass_tracking(
    hitMerger,
    relMerger,
    passes=passes,
    common=COMMON,
    ambiguity=dict(MaximumSharedHits=0, NMeasurementsMin=4),
    split_max_chi2=50,
    output="ACTSTracks",
)

ApplicationMgr(
    TopAlg=[hitMerger, relMerger] + tracking_algs,
    EvtSel="NONE",
    EvtMax=int(os.environ.get("ACTS_NEVT", "-1")),
    ExtSvc=[eds, geoservice, actsgeoservice],
    OutputLevel=INFO,
)