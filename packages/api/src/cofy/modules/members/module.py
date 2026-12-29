from typing import TYPE_CHECKING, Annotated, Any, Literal

from energy_cost import Contract
from pydantic import Field

from cofy.api import Module, ModuleSettings, NotFoundError, Referable
from cofy.api.errors import problem_response

from .model import ECContractResponse, MeterType, VerifyMemberRequest
from .source import MemberSource, MemberSourceSettings

if TYPE_CHECKING:
    # Published at runtime by finalize(); the base class is the static stand-in.
    AnyMemberSourceSettings = MemberSourceSettings


class MembersModuleSettings(ModuleSettings):
    type: Literal["members"] = "members"
    source: Annotated["AnyMemberSourceSettings", Referable("member_source", family=MemberSourceSettings)] = Field(
        description="Where the members come from."
    )


class MembersModule(Module, settings=MembersModuleSettings):
    type: str = "members"
    type_description: str = (
        "Lists the members of the community, verifies their activation codes and serves their contract history."
    )

    def __init__(self, *, source: MemberSource, **kwargs):
        self.source: MemberSource = source
        super().__init__(**kwargs)

    def init_routes(self):
        self.add_api_route(
            "/",
            self.source.list,
            methods=["GET"],
            summary="List members",
            response_model=list.__class_getitem__(self.source.response_model),
        )
        self.add_api_route(
            "/verify",
            self.verify,
            methods=["POST"],
            summary="Verify member activation code",
            response_model=self.source.response_model,
            responses={404: problem_response("Member not found")},
        )
        self.add_api_route(
            "/{member_id}",
            self.get_by_id,
            methods=["GET"],
            summary="Get member by ID",
            response_model=self.source.response_model,
            responses={404: problem_response("Member not found")},
        )
        self.add_api_route(
            "/{member_id}/contracts/{ean}",
            self.get_contract_history,
            methods=["GET"],
            summary="Get contract history for a specific meter (identified by EAN) belonging to a member",
            response_model=list[ECContractResponse],
            responses={404: problem_response("Member or contract not found")},
        )

    def get_by_id(self, member_id: str) -> Any:
        member = self.source.get(member_id)
        if member is None:
            raise NotFoundError("Member not found")
        return member

    def verify(self, body: VerifyMemberRequest) -> Any:
        member = self.source.verify(body.activation_code)
        if member is None:
            raise NotFoundError("Member not found")
        return member

    def get_contract_history(self, member_id: str, ean: str, meter_type: MeterType | None = None) -> list[Contract]:
        member = self.source.get(member_id)
        if member is None:
            raise NotFoundError("Member not found")
        history = member.get_contract_history_for_ean(ean, meter_type)
        if history is not None:
            return history
        raise NotFoundError("No contract history found for the specified EAN")
